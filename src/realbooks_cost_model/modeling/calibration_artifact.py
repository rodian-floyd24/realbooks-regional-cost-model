"""The versioned calibration artifact (reliability prompt §5).

Every interval/quantile estimator from Stage 2 onward emits one of these — never
a bare static quantile. A static conformal quantile with no provenance is, by
§3.8, not a valid artifact.

The drift/trust fields (``recent_vs_historical_coverage_delta``,
``exchangeability_flag``, ``fallback_action``) are REQUIRED to exist from Stage 2;
at Stage 2 they may be ``WARN``/unset, but the fields are populated so the schema
is stable when Stage 3 makes them load-bearing. A ``FAIL`` flag must never serve
silently: the ``fallback_action`` is what the serving layer does instead.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

# §5 grouping strategies, coarsest -> finest. Stage 2 is always "global"; Stage 3
# descends only as the confirmed mass gate permits (see stage0_governance).
VALID_GROUPING_STRATEGIES = (
    "global",
    "scope_tier",
    "scope_tier_x_job_size",
    "scope_x_region",
)

# Exchangeability flag vocabulary + default tolerances (recent-vs-historical
# coverage delta). Conservative (§2.5): wider gap -> worse flag -> wider fallback.
FLAG_PASS = "PASS"
FLAG_WARN = "WARN"
FLAG_FAIL = "FAIL"
VALID_FLAGS = (FLAG_PASS, FLAG_WARN, FLAG_FAIL)
EXCHANGEABILITY_WARN_DELTA = 0.10
EXCHANGEABILITY_FAIL_DELTA = 0.20

# What the serving layer does when the flag is not PASS.
DEFAULT_FALLBACK_ACTION = "widen_intervals_and_route_high_value_to_human"


def classify_exchangeability(delta: float | None) -> str:
    """Map a recent-vs-historical coverage delta to PASS/WARN/FAIL.

    ``None`` (delta not computable — e.g. too little recent mass) is treated as
    ``WARN``, never ``PASS``: absence of evidence is not evidence of stability.
    """
    if delta is None:
        return FLAG_WARN
    magnitude = abs(delta)
    if magnitude >= EXCHANGEABILITY_FAIL_DELTA:
        return FLAG_FAIL
    if magnitude >= EXCHANGEABILITY_WARN_DELTA:
        return FLAG_WARN
    return FLAG_PASS


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class CalibrationArtifact:
    """Versioned calibration provenance for one interval/quantile estimator."""

    # Required §5 fields.
    calibration_window_start: str | None
    calibration_window_end: str | None
    n_calibration_rows: int
    grouping_strategy: str
    coverage_level: float
    model_version: str
    feature_version: str
    recent_vs_historical_coverage_delta: float | None
    exchangeability_flag: str
    fallback_action: str
    generated_at: str = field(default_factory=_utc_now_iso)
    # Honest labeling — Stage 2 intervals are provisional & marginal, never
    # described as conditionally reliable.
    label: str = "provisional_marginal"

    def __post_init__(self) -> None:
        if self.grouping_strategy not in VALID_GROUPING_STRATEGIES:
            raise ValueError(
                f"grouping_strategy must be one of {VALID_GROUPING_STRATEGIES}; "
                f"got {self.grouping_strategy!r}"
            )
        if self.exchangeability_flag not in VALID_FLAGS:
            raise ValueError(
                f"exchangeability_flag must be one of {VALID_FLAGS}; "
                f"got {self.exchangeability_flag!r}"
            )
        if not 0.0 < self.coverage_level < 1.0:
            raise ValueError(f"coverage_level must be in (0,1); got {self.coverage_level}")
        if self.n_calibration_rows < 0:
            raise ValueError("n_calibration_rows must be non-negative")

    @property
    def serves_silently(self) -> bool:
        """A FAIL artifact must NOT serve silently (the fallback must fire)."""
        return self.exchangeability_flag != FLAG_FAIL

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, **kwargs) -> str:
        return json.dumps(self.to_dict(), indent=2, **kwargs)


REQUIRED_FIELDS = (
    "calibration_window_start",
    "calibration_window_end",
    "n_calibration_rows",
    "grouping_strategy",
    "coverage_level",
    "model_version",
    "feature_version",
    "generated_at",
    "recent_vs_historical_coverage_delta",
    "exchangeability_flag",
    "fallback_action",
)


def assert_all_section5_fields_present(artifact: CalibrationArtifact) -> None:
    """Raise if any §5-required field is missing from the artifact dict."""
    data = artifact.to_dict()
    missing = [f for f in REQUIRED_FIELDS if f not in data]
    if missing:
        raise ValueError(f"calibration artifact missing §5 fields: {missing}")
