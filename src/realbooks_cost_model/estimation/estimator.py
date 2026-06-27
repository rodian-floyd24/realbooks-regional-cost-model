"""Deterministic empirical-median cost estimator (the product estimator).

One contract for both Projects and the AI agents. Central values are
credibility-weighted empirical medians with hierarchical fallback; ranges are
observed empirical quantiles (NOT model variance / not a confidence interval).
Aggregation to room/project sums centrals and combines item ranges in quadrature
rather than naively summing bounds. See docs/estimate_contract.md.
"""
from __future__ import annotations

import math

import pandas as pd

from realbooks_cost_model.estimation.contracts import (
    EstimateRequest,
    ItemEstimate,
    ProjectEstimate,
    RoomEstimate,
)
from realbooks_cost_model.estimation.credibility import (
    ENGINEERING_PRIOR_K,
    blend,
    classify_support,
    credibility_label,
    credibility_weight,
)
from realbooks_cost_model.estimation.sources import OBSERVED_INTERNAL_SOURCE_TYPES

_GEO = [("zip", "zip_code"), ("county", "county"), ("metro", "metro_area"), ("state", "state")]
_SUPPORT_RANK = {"sparse": 0, "moderate": 1, "high": 2}
_DISCLAIMER = ("Empirical estimate; not a contractor quote. Range is observed "
               "quantiles, not a confidence interval.")


def _norm(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip().lower()
    return s or None


class CostEstimator:
    """Fit on canonical observed transactions; estimate items/rooms/projects."""

    def __init__(self, min_support: int = 3, k: int = ENGINEERING_PRIOR_K,
                 low_q: float = 0.25, high_q: float = 0.75) -> None:
        self.min_support = min_support
        self.k = k
        self.low_q = low_q
        self.high_q = high_q
        self._df: pd.DataFrame | None = None

    def fit(self, df: pd.DataFrame) -> "CostEstimator":
        d = df.copy()
        d["amount"] = pd.to_numeric(d["amount"], errors="coerce")
        d = d[d["amount"].notna() & (d["amount"] > 0)]
        for col in ("category", "subcategory", "county", "metro_area", "state"):
            d[col] = d[col].map(_norm) if col in d.columns else None
        d["zip_code"] = d["zip_code"].map(lambda v: None if pd.isna(v) else str(v).split(".")[0]) \
            if "zip_code" in d.columns else None
        if "source_type" not in d.columns:
            d["source_type"] = "internal_realbooks"
        self._df = d.reset_index(drop=True)
        return self

    # -- item ---------------------------------------------------------------
    def estimate_item(self, req: EstimateRequest) -> ItemEstimate:
        if self._df is None or self._df.empty:
            raise ValueError("CostEstimator must be fit on non-empty data before estimate.")
        df = self._df
        cat, sub = _norm(req.category), _norm(req.subcategory)
        geos = [(label, col, _norm(getattr(req, "zip_code" if label == "zip" else
                                           "metro" if label == "metro" else label)))
                for label, col in _GEO]
        geos = [(label, col, val) for label, col, val in geos if val]

        candidates: list[tuple[str, str, dict]] = []
        if sub:
            for label, col, val in geos:
                candidates.append((f"subcategory×{label}", label, {"category": cat, "subcategory": sub, col: val}))
            candidates.append(("subcategory", "none", {"category": cat, "subcategory": sub}))
        for label, col, val in geos:
            candidates.append((f"category×{label}", label, {"category": cat, col: val}))
        candidates.append(("category", "none", {"category": cat}))
        candidates.append(("global", "none", {}))

        trace: list[str] = []
        collected: list[tuple[str, str, pd.DataFrame]] = []
        for label, geo_level, filt in candidates:
            cohort = self._cohort(df, filt)
            trace.append(f"{label}:n={len(cohort)}")
            if len(cohort):
                collected.append((label, geo_level, cohort))

        if not collected:
            raise ValueError(f"No observed data for category {req.category!r}.")

        chosen_i = next((i for i, (_, _, c) in enumerate(collected)
                         if len(c) >= self.min_support), len(collected) - 1)
        prior_i = next((j for j in range(chosen_i + 1, len(collected))
                        if len(collected[j][2])), chosen_i)
        label, geo_level, cohort = collected[chosen_i]
        prior_cohort = collected[prior_i][2]

        amounts = cohort["amount"]
        n = int(len(amounts))
        local_median = float(amounts.median())
        prior_median = float(prior_cohort["amount"].median())
        q = float(req.quantity)
        central = blend(local_median, prior_median, n, self.k) * q
        low = float(amounts.quantile(self.low_q)) * q
        high = float(amounts.quantile(self.high_q)) * q

        cred_w = credibility_weight(n, self.k)
        support = classify_support(n)
        source_basis = self._source_basis(cohort)
        warnings = self._item_warnings(label, geo_level, support, bool(geos), source_basis)

        return ItemEstimate(
            central_estimate=round(central, 2),
            low_estimate=round(low, 2),
            high_estimate=round(high, 2),
            category=req.category, subcategory=req.subcategory, room=req.room, quantity=q,
            geographic_level_used=geo_level if geo_level in
            {"zip", "county", "metro", "state"} else "none",
            sample_support=n, support_class=support,
            credibility=round(cred_w, 3), credibility_label=credibility_label(cred_w),
            source_basis=source_basis, fallback_level=label, fallback_trace=trace,
            warnings=warnings,
        )

    # -- room / project -----------------------------------------------------
    def estimate_room(self, room: str, requests: list[EstimateRequest]) -> RoomEstimate:
        items = [self.estimate_item(_with_room(r, room)) for r in requests]
        agg = _aggregate(items)
        return RoomEstimate(room=room, items=items, **agg)

    def estimate_project(self, requests: list[EstimateRequest]) -> ProjectEstimate:
        rooms: dict[str, list[EstimateRequest]] = {}
        for r in requests:
            rooms.setdefault(r.room or "unassigned", []).append(r)
        room_estimates = [self.estimate_room(name, reqs) for name, reqs in rooms.items()]
        agg = _aggregate(room_estimates)
        return ProjectEstimate(rooms=room_estimates, **agg)

    # -- internals ----------------------------------------------------------
    def _cohort(self, df: pd.DataFrame, filt: dict) -> pd.DataFrame:
        mask = pd.Series(True, index=df.index)
        for col, val in filt.items():
            if val is None or col not in df.columns:
                return df.iloc[0:0]
            mask &= df[col] == val
        return df[mask]

    def _source_basis(self, cohort: pd.DataFrame) -> dict[str, float]:
        st = cohort.get("source_type")
        if st is None or len(st) == 0:
            return {"observed_internal": 1.0, "external_benchmark": 0.0}
        observed = float(st.astype(str).str.lower().isin(OBSERVED_INTERNAL_SOURCE_TYPES).mean())
        return {"observed_internal": round(observed, 3),
                "external_benchmark": round(1.0 - observed, 3)}

    def _item_warnings(self, level, geo_level, support, geo_provided, source_basis) -> list[str]:
        w = [_DISCLAIMER]
        if support == "sparse":
            w.append("Sparse support; estimate shrinks toward a broader cohort.")
        if level in ("category", "global"):
            w.append(f"Fell back to '{level}' cohort (not subcategory/geo-specific).")
        if geo_provided and geo_level == "none":
            w.append("Location provided but not used (insufficient local support).")
        if source_basis.get("external_benchmark", 0.0) > 0.5:
            w.append("Benchmark-heavy cohort; limited observed-truth support.")
        return w


def _with_room(req: EstimateRequest, room: str) -> EstimateRequest:
    return req if req.room == room else req.model_copy(update={"room": room})


def _aggregate(children: list) -> dict:
    # Central rolls up additively. Each side of the band is combined in quadrature
    # using per-item gaps *measured from that item's central*, so the aggregate
    # band is always within the naive additive band (sqrt(sum sq) <= sum) and
    # handles centrals that sit off the midpoint of their own range.
    central = sum(c.central_estimate for c in children)
    low_gap = math.sqrt(sum((c.central_estimate - c.low_estimate) ** 2 for c in children))
    high_gap = math.sqrt(sum((c.high_estimate - c.central_estimate) ** 2 for c in children))
    naive_low = round(sum(c.low_estimate for c in children), 2)
    naive_high = round(sum(c.high_estimate for c in children), 2)
    supports = [c.sample_support for c in children] or [0]
    classes = [c.support_class for c in children] or ["sparse"]
    worst = min(classes, key=lambda s: _SUPPORT_RANK[s])
    warnings = list(dict.fromkeys(w for c in children for w in c.warnings))
    warnings.append("Aggregate range combines item ranges in quadrature "
                    "(independence approximation), not a statistical CI.")
    return {
        "central_estimate": round(central, 2),
        "low_estimate": round(max(0.0, central - low_gap), 2),
        "high_estimate": round(central + high_gap, 2),
        "naive_low": naive_low, "naive_high": naive_high,
        "sample_support": int(min(supports)), "support_class": worst,
        "warnings": warnings,
    }
