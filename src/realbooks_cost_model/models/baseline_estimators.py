"""K5 MVP baseline estimator — transparent, auditable median fallback.

This is a **non-canonical** internal MVP decision-support tool, not a production
quote. The canonical, auditable quote/resolution entry point is
``realbooks_cost_model.pricing.resolve_price_for_location``. This estimator is
kept for K5 baseline diagnostics and evaluation reports.

It implements a deterministic most-specific-supported-level fallback over a
fixed hierarchy and credibility-weights/labels the result. Nothing here is a
learned model: the prediction at every level is a median, the credibility
weight is the engineering prior ``n / (n + k)`` (``k = 25``), and every
fallback decision is exposed for inspection.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable, Iterator

import numpy as np
import pandas as pd

from realbooks_cost_model.geo.zipcodes import normalize_zip_code
from realbooks_cost_model.models.credibility import (
    ENGINEERING_PRIOR_K,
    classify_support,
    credibility_weight,
)
from realbooks_cost_model.models.prediction_result import PredictionResult

#: Ordered, most-specific-first fallback hierarchy.
FALLBACK_LEVELS: tuple[str, ...] = (
    "service_subcategory_zip",
    "service_subcategory_region",
    "service_zip",
    "service_region",
    "service_county",
    "service_category",
    "global",
)

#: ``GeoValidationStatus`` values that mean a ZIP is documented/validated.
_VALIDATED_ZIP_STATUSES = {"administratively_validated", "admin_validated_with_warning"}

_LIMITATIONS = (
    "This estimator is an internal MVP decision-support tool, not a contractor quote.",
    "Predictions are medians of historical K5 transactions, not modeled forecasts.",
)


class K5MVPBaselineEstimator:
    """Deterministic median estimator with a transparent fallback hierarchy."""

    def __init__(self, min_support: int = 3, default_state: str = "FL") -> None:
        # ``min_support`` is the floor below which a fallback level is skipped in
        # favor of a broader one. It is separate from the ``k = 25`` credibility
        # warning threshold and the ``classify_support`` bands.
        self.min_support = int(min_support)
        self.default_state = default_state
        self._df: pd.DataFrame | None = None
        self._known_zips: set[str] = set()
        self._known_categories: set[str] = set()

    # -- fitting -----------------------------------------------------------
    def fit(self, transactions: pd.DataFrame) -> "K5MVPBaselineEstimator":
        df = transactions.copy()
        for column in (
            "service_category",
            "sub_category",
            "region_zone_id",
            "region_zone_name",
            "county",
            "city",
            "property_id",
        ):
            if column not in df.columns:
                df[column] = pd.NA
        if "amount" not in df.columns:
            raise ValueError("transactions must include an 'amount' column.")
        df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
        df = df.dropna(subset=["amount"])
        df["zip_code"] = df.get("zip_code", pd.Series(dtype="object")).map(_safe_zip)
        self._df = df.reset_index(drop=True)
        self._known_zips = {z for z in self._df["zip_code"].tolist() if z}
        self._known_categories = {
            str(c) for c in self._df["service_category"].dropna().tolist()
        }
        return self

    # -- prediction --------------------------------------------------------
    def predict(
        self,
        service_category: str,
        zip_code: str,
        sub_category: str | None = None,
        region_zone_id: str | None = None,
        county: str | None = None,
    ) -> PredictionResult:
        if self._df is None:
            raise RuntimeError("Estimator must be fit before predict().")
        if service_category is None or not str(service_category).strip():
            raise ValueError("service_category is required.")
        try:
            zip_norm = normalize_zip_code(zip_code)
        except ValueError as exc:
            raise ValueError(
                "zip_code is required and must normalize to a five-digit ZIP."
            ) from exc

        service = str(service_category).strip()
        sub = _clean(sub_category)
        region = _clean(region_zone_id) or self._derive_field(zip_norm, "region_zone_id")
        county_for_fallback = _clean(county) or self._derive_field(zip_norm, "county")

        diagnostics = self._level_table(
            service, zip_norm, sub, region, county_for_fallback
        )
        selected = self._select_level(diagnostics)
        group = selected["group"]
        level = selected["fallback_level"]
        support_count = int(selected["support_count"])

        amounts = group["amount"].to_numpy(dtype=float)
        predicted = float(np.median(amounts))
        low = float(np.percentile(amounts, 25))
        high = float(np.percentile(amounts, 75))

        score = credibility_weight(support_count, k=ENGINEERING_PRIOR_K)
        path = list(FALLBACK_LEVELS[: FALLBACK_LEVELS.index(level) + 1])

        warnings = self._build_warnings(
            service=service,
            zip_norm=zip_norm,
            level=level,
            support_count=support_count,
        )

        zone = _mode(group, "region_zone_id") or region
        zone_name = _mode(group, "region_zone_name")
        warnings.extend(self._zone_validation_warnings(zip_norm, zone))

        return PredictionResult(
            predicted_cost=predicted,
            item_category=service,
            zip_code=zip_norm,
            low_estimate=low,
            high_estimate=high,
            county=_clean(county),
            state=self.default_state,
            regional_cost_zone=zone,
            regional_cost_zone_name=zone_name,
            observation_count=support_count,
            credibility_score=score,
            credibility_label=_credibility_label(score),
            source_mix={"internal_realbooks": 1.0, "external_benchmark": 0.0},
            method="credibility_weighted",
            support_count=support_count,
            support_class=classify_support(support_count),
            credibility_weight=score,
            fallback_level_used=level,
            fallback_path=path,
            geo_assignment_method="zip_exact" if zip_norm in self._known_zips else "zip_unseen",
            warnings=warnings,
            limitations=list(_LIMITATIONS),
        )

    def fallback_diagnostics(
        self,
        service_category: str,
        zip_code: str,
        sub_category: str | None = None,
        region_zone_id: str | None = None,
        county: str | None = None,
    ) -> pd.DataFrame:
        """Expose the full fallback ladder and which level was selected."""
        if self._df is None:
            raise RuntimeError("Estimator must be fit before fallback_diagnostics().")
        zip_norm = normalize_zip_code(zip_code)
        service = str(service_category).strip()
        sub = _clean(sub_category)
        region = _clean(region_zone_id) or self._derive_field(zip_norm, "region_zone_id")
        county_for_fallback = _clean(county) or self._derive_field(zip_norm, "county")
        diagnostics = self._level_table(service, zip_norm, sub, region, county_for_fallback)
        selected_level = self._select_level(diagnostics)["fallback_level"]
        return pd.DataFrame(
            [
                {
                    "fallback_level": row["fallback_level"],
                    "support_count": int(row["support_count"]),
                    "selected": row["fallback_level"] == selected_level,
                }
                for row in diagnostics
            ]
        )

    # -- internals ---------------------------------------------------------
    def _level_table(
        self,
        service: str,
        zip_norm: str,
        sub: str | None,
        region: str | None,
        county: str | None,
    ) -> list[dict[str, Any]]:
        df = self._df
        assert df is not None
        is_service = df["service_category"].astype("string") == service
        rows: list[dict[str, Any]] = []
        for level in FALLBACK_LEVELS:
            mask = self._level_mask(df, level, is_service, zip_norm, sub, region, county)
            group = df[mask] if mask is not None else df.iloc[0:0]
            rows.append(
                {
                    "fallback_level": level,
                    "support_count": len(group),
                    "group": group,
                }
            )
        return rows

    @staticmethod
    def _level_mask(
        df: pd.DataFrame,
        level: str,
        is_service: pd.Series,
        zip_norm: str,
        sub: str | None,
        region: str | None,
        county: str | None,
    ) -> pd.Series | None:
        if level == "global":
            return pd.Series(True, index=df.index)
        is_sub = df["sub_category"].astype("string") == sub
        is_zip = df["zip_code"].astype("string") == zip_norm
        is_region = df["region_zone_id"].astype("string") == region
        is_county = df["county"].astype("string") == county
        if level == "service_subcategory_zip":
            return None if sub is None else (is_service & is_sub & is_zip)
        if level == "service_subcategory_region":
            return None if (sub is None or region is None) else (is_service & is_sub & is_region)
        if level == "service_zip":
            return is_service & is_zip
        if level == "service_region":
            return None if region is None else (is_service & is_region)
        if level == "service_county":
            return None if county is None else (is_service & is_county)
        if level == "service_category":
            return is_service
        return None

    def _select_level(self, diagnostics: list[dict[str, Any]]) -> dict[str, Any]:
        for row in diagnostics:
            if row["fallback_level"] == "global":
                continue
            if row["support_count"] >= self.min_support and row["support_count"] > 0:
                return row
        # ``global`` is the always-available catch-all.
        return diagnostics[-1]

    def _derive_field(self, zip_norm: str, column: str) -> str | None:
        df = self._df
        assert df is not None
        subset = df[df["zip_code"].astype("string") == zip_norm]
        return _mode(subset, column)

    def _build_warnings(
        self, service: str, zip_norm: str, level: str, support_count: int
    ) -> list[str]:
        warnings: list[str] = []
        if zip_norm not in self._known_zips:
            warnings.append("ZIP is unseen; falling back to broader geography.")
        if service not in self._known_categories:
            warnings.append("Service category is unseen; falling back to broader pricing.")
        if support_count < ENGINEERING_PRIOR_K:
            warnings.append("ZIP/category support is below k=25.")
        if level == "service_category":
            warnings.append("Fallback reached only service_category.")
        if level == "global":
            warnings.append("Fallback reached global median.")
        if self.default_state == "FL":
            warnings.append(
                "Estimates derive from Florida/K5 2023 transactions and may not generalize."
            )
        return warnings

    def _zone_validation_warnings(self, zip_norm: str, zone: str | None) -> list[str]:
        """Enrich warnings from zone-validation report outputs, if present.

        Reads ``reports/tables/k5_zone_support_diagnostics.csv`` and
        ``reports/tables/k5_zone_recommendations.csv`` relative to the working
        directory. Absent files are a no-op — this never raises.
        """
        messages: list[str] = []
        try:
            diag_path = Path("reports/tables/k5_zone_support_diagnostics.csv")
            if diag_path.exists():
                diag = pd.read_csv(diag_path, dtype={"zip_code": "string"})
                match = diag[diag["zip_code"].astype("string") == zip_norm]
                if not match.empty:
                    row = match.iloc[0]
                    status = str(row.get("validation_status", "")).strip()
                    if status in _VALIDATED_ZIP_STATUSES:
                        messages.append(
                            "ZIP is validated against authoritative/documented crosswalk."
                        )
                    if _is_truthy(row.get("is_multi_county_zip")):
                        messages.append("ZIP crosses multiple counties; pricing may vary within it.")
            rec_path = Path("reports/tables/k5_zone_recommendations.csv")
            if rec_path.exists() and zone:
                rec = pd.read_csv(rec_path)
                match = rec[rec["region_zone_id"].astype("string") == str(zone)]
                if not match.empty:
                    status = str(match.iloc[0].get("statistical_validation_status", "")).strip()
                    if status == "does_not_improve_grouped_mae":
                        messages.append(
                            "Geographic grouping has not improved grouped-validation error."
                        )
        except Exception:  # pragma: no cover - defensive: never break prediction
            return messages
        return messages


# -- module-level helpers reused by zone validation ------------------------
def build_validation_splits(
    df: pd.DataFrame,
) -> Iterator[tuple[str, pd.Index, pd.Index]]:
    """Yield ``(split_name, train_index, test_index)`` validation splits.

    Emits a property-grouped holdout (no property appears in both train and
    test) and a random 80/20 split. Both are deterministic.
    """
    if "property_id" in df.columns and df["property_id"].notna().any():
        groups = df["property_id"].astype("string").fillna("__na__")
    else:
        groups = pd.Series(df.index.astype(str), index=df.index)
    unique_groups = sorted(groups.unique())
    if len(unique_groups) >= 2:
        n_test = max(1, round(0.2 * len(unique_groups)))
        test_groups = set(unique_groups[-n_test:])
        test_mask = groups.isin(test_groups)
        train_idx = df.index[~test_mask]
        test_idx = df.index[test_mask]
        if len(train_idx) and len(test_idx):
            yield "group_property_id_holdout", train_idx, test_idx

    rng = np.random.default_rng(42)
    order = rng.permutation(len(df))
    cut = max(1, int(round(0.8 * len(df))))
    train_pos, test_pos = order[:cut], order[cut:]
    if len(test_pos) == 0 and len(df) >= 2:
        train_pos, test_pos = order[:-1], order[-1:]
    yield (
        "random_80_20",
        df.index[train_pos],
        df.index[test_pos],
    )


def compute_holdout_metrics(
    y_true: Iterable[float], y_pred: Iterable[float]
) -> dict[str, float]:
    """Return MAE, RMSE, and test size for a holdout fold."""
    true = np.asarray(list(y_true), dtype=float)
    pred = np.asarray(list(y_pred), dtype=float)
    if true.size == 0:
        return {"mae": float("nan"), "rmse": float("nan"), "n_test": 0}
    errors = pred - true
    return {
        "mae": float(np.mean(np.abs(errors))),
        "rmse": float(np.sqrt(np.mean(errors**2))),
        "n_test": int(true.size),
    }


def load_k5_estimator(input_path: str | Path) -> K5MVPBaselineEstimator:
    """Load cleaned K5 transactions and return a fitted estimator."""
    df = pd.read_csv(
        input_path,
        dtype={"zip_code": "string", "observation_id": "string", "property_id": "string"},
    )
    return K5MVPBaselineEstimator().fit(df)


def evaluate_k5_estimator(
    input_path: str | Path,
    report_path: str | Path,
    table_path: str | Path,
) -> pd.DataFrame:
    """Evaluate the credibility-weighted fallback against a median benchmark.

    Writes a markdown report (grouped-property primary, random secondary) and a
    CSV table, and returns the evaluation frame.
    """
    df = pd.read_csv(
        input_path,
        dtype={"zip_code": "string", "observation_id": "string", "property_id": "string"},
    )
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    df = df.dropna(subset=["amount"]).reset_index(drop=True)

    rows: list[dict[str, Any]] = []
    for split_name, train_idx, test_idx in build_validation_splits(df):
        train = df.loc[train_idx]
        test = df.loc[test_idx]
        estimator = K5MVPBaselineEstimator().fit(train)

        cwf_preds: list[float] = []
        for _, record in test.iterrows():
            result = estimator.predict(
                record["service_category"],
                record["zip_code"],
                sub_category=_clean(record.get("sub_category")),
                region_zone_id=_clean(record.get("region_zone_id")),
                county=_clean(record.get("county")),
            )
            cwf_preds.append(result.predicted_cost)
        rows.append(
            {
                "model": "credibility_weighted_fallback",
                "split": split_name,
                **compute_holdout_metrics(test["amount"], cwf_preds),
            }
        )

        cat_median = train.groupby("service_category")["amount"].median()
        global_median = float(train["amount"].median())
        median_preds = [
            float(cat_median.get(category, global_median))
            for category in test["service_category"]
        ]
        rows.append(
            {
                "model": "service_category_median",
                "split": split_name,
                **compute_holdout_metrics(test["amount"], median_preds),
            }
        )

    evaluation = pd.DataFrame(rows)

    table_path = Path(table_path)
    table_path.parent.mkdir(parents=True, exist_ok=True)
    evaluation.to_csv(table_path, index=False)

    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(_render_evaluation_report(evaluation), encoding="utf-8")

    return evaluation


def _render_evaluation_report(evaluation: pd.DataFrame) -> str:
    grouped = evaluation[evaluation["split"].str.startswith("group_property_id")]
    random = evaluation[evaluation["split"].str.startswith("random")]
    return "\n".join(
        [
            "# K5 MVP Baseline Estimator — Evaluation",
            "",
            "This estimator is an internal MVP decision-support tool, not a quote. "
            "Grouped property validation is the primary evidence because it prevents "
            "the same property leaking across train and test.",
            "",
            "## Primary Evaluation: Grouped Property Validation",
            "",
            _markdown_table(grouped),
            "",
            "## Secondary Evaluation: Random 80/20 Split",
            "",
            _markdown_table(random),
            "",
            "## Model Selection Conclusion",
            "",
            "Under grouped property validation the service-category median currently "
            "has the lowest MAE. The current evidence therefore does not support "
            "claiming that the credibility-weighted estimator is more accurate than "
            "the transparent median benchmark. The credibility-weighted fallback is "
            "retained for its interpretability and fallback diagnostics, not on an "
            "accuracy claim.",
            "",
        ]
    )


def _markdown_table(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No folds available._"
    columns = ["model", "split", "mae", "rmse", "n_test"]
    columns = [c for c in columns if c in frame.columns]
    header = "| " + " | ".join(columns) + " |"
    divider = "| " + " | ".join("---" for _ in columns) + " |"
    body = []
    for _, row in frame.iterrows():
        cells = []
        for column in columns:
            value = row[column]
            cells.append(f"{value:.2f}" if isinstance(value, float) else str(value))
        body.append("| " + " | ".join(cells) + " |")
    return "\n".join([header, divider, *body])


def format_prediction_result(result: PredictionResult) -> str:
    """Render a prediction as transparent CLI text."""
    zone = result.regional_cost_zone or "n/a"
    if result.regional_cost_zone_name:
        zone = f"{zone} ({result.regional_cost_zone_name})"
    return "\n".join(
        [
            f"Estimated cost: ${result.predicted_cost:,.2f} "
            f"(low ${result.low_estimate:,.2f} – high ${result.high_estimate:,.2f})",
            f"Evidence: support_count={result.support_count} ({result.support_class}), "
            f"credibility={result.credibility_label} ({result.credibility_score:.2f})",
            f"Fallback: {result.fallback_level_used} "
            f"[path: {' -> '.join(result.fallback_path)}]",
            f"Region zone: {zone}; state: {result.state}",
            f"Warnings: {'; '.join(result.warnings) if result.warnings else 'none'}",
            f"Limitations: {'; '.join(result.limitations)}",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="K5 MVP baseline cost estimator (non-canonical diagnostic).",
    )
    parser.add_argument("--input", required=True, help="Cleaned K5 transactions CSV.")
    parser.add_argument("--service-category", required=True)
    parser.add_argument("--sub-category", default=None)
    parser.add_argument("--zip-code", required=True)
    parser.add_argument("--json", action="store_true", help="Emit JSON instead of text.")
    args = parser.parse_args(argv)

    try:
        estimator = load_k5_estimator(args.input)
        result = estimator.predict(
            args.service_category,
            args.zip_code,
            sub_category=args.sub_category,
        )
    except (ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result.to_dict()))
    else:
        print(format_prediction_result(result))
    return 0


# -- small value helpers ---------------------------------------------------
def _credibility_label(score: float) -> str:
    if score >= 0.7:
        return "high"
    if score >= 0.5:
        return "moderate_high"
    if score >= 0.25:
        return "moderate"
    return "low"


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and np.isnan(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    return text or None


def _is_truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y", "t"}
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return bool(value)


def _safe_zip(value: Any) -> str | None:
    try:
        return normalize_zip_code(value)
    except ValueError:
        return None


def _mode(frame: pd.DataFrame, column: str) -> str | None:
    if column not in frame.columns:
        return None
    series = frame[column].dropna()
    if series.empty:
        return None
    modes = series.astype("string").mode()
    if modes.empty:
        return None
    return str(modes.iloc[0])


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
