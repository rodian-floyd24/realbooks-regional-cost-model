"""Temporal normalization: deflate nominal amounts to constant dollars.

The canonical dataset spans 2022-2023, so a $100 charge in early 2022 and one in
late 2023 are not comparable in nominal terms (~6% CPI drift between them). This
module deflates amounts to a common base period using a monthly price index:

    real_amount = nominal * index[base_period] / index[period_of_transaction]

The default index is BLS CPI-U (``data/reference/price_index_monthly.csv``,
produced by ``scripts/collect_price_index.py``). It is a **deflator only** — never
training truth and never a geographic feature (recorded as such in the approval
manifest). Periods not covered by the index are left nominal and counted, never
silently dropped.
"""
from __future__ import annotations

import os

import pandas as pd

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PRICE_INDEX_PATH = os.path.join(_REPO_ROOT, "data", "reference", "price_index_monthly.csv")


def to_period(date) -> str | None:
    """Parse a date(-like) value to a ``YYYY-MM`` period, or None if unparseable."""
    ts = pd.to_datetime(date, errors="coerce")
    if pd.isna(ts):
        return None
    return f"{ts.year:04d}-{ts.month:02d}"


def load_price_index(path: str | os.PathLike[str] = PRICE_INDEX_PATH) -> dict[str, float]:
    """Load the monthly price index as ``{YYYY-MM: index_value}``."""
    df = pd.read_csv(path)
    return {str(p): float(v) for p, v in zip(df["period"], df["index_value"])}


class PriceIndex:
    """A monthly price index that deflates nominal amounts to a base period."""

    def __init__(self, index: dict[str, float], base_period: str | None = None) -> None:
        if not index:
            raise ValueError("price index is empty")
        self.index = {str(k): float(v) for k, v in index.items()}
        # Default base = the most recent month, i.e. express everything in latest dollars.
        self.base_period = str(base_period) if base_period is not None else max(self.index)
        if self.base_period not in self.index:
            raise ValueError(f"base_period {self.base_period!r} not in index "
                             f"({min(self.index)}..{max(self.index)})")

    @classmethod
    def load(cls, path: str | os.PathLike[str] = PRICE_INDEX_PATH,
             base_period: str | None = None) -> "PriceIndex":
        return cls(load_price_index(path), base_period)

    def factor(self, period: str | None) -> float | None:
        if period is None or period not in self.index:
            return None
        return self.index[self.base_period] / self.index[period]

    def deflate(self, amount, date) -> float | None:
        """Deflate one nominal amount by its date; None if amount/period unusable."""
        if amount is None or (isinstance(amount, float) and pd.isna(amount)):
            return None
        f = self.factor(to_period(date))
        return None if f is None else float(amount) * f

    def deflate_frame(self, df: pd.DataFrame, amount_col: str = "amount",
                      date_col: str = "transaction_date") -> tuple[pd.DataFrame, dict]:
        """Return (deflated copy, coverage stats). Uncovered rows keep nominal value.

        Adds ``nominal_amount`` (the pre-deflation value) and ``price_index_period``
        so the adjustment is auditable. ``amount_col`` is replaced in-place with the
        real (base-period) amount where the period is covered.
        """
        out = df.copy()
        periods = out[date_col].map(to_period)
        factors = periods.map(lambda p: self.factor(p))
        covered = factors.notna()
        out["nominal_amount"] = pd.to_numeric(out[amount_col], errors="coerce")
        out["price_index_period"] = periods
        out[amount_col] = out["nominal_amount"].where(~covered,
                                                       out["nominal_amount"] * factors)
        stats = {
            "base_period": self.base_period,
            "rows": int(len(out)),
            "covered": int(covered.sum()),
            "uncovered": int((~covered).sum()),
        }
        return out, stats
