from __future__ import annotations

from hashlib import sha256
from pathlib import Path


ADR_DIR = Path("docs/adr")
ADR_0012 = ADR_DIR / "0012-positive-billing-estimator-and-zero-weight-geography.md"
ADR_0013 = ADR_DIR / "0013-operational-feedback-loop-and-modeling-moratorium.md"
ADR_0014 = (
    ADR_DIR
    / "0014-evidence-tier-serving-global-abstention-and-prospective-pilot-governance.md"
)
ACCEPTED_ADR_0013_SHA256 = (
    "88027e790f75cb7b83b36b9c28f2523d8f631ef6c723f95afae9a92157ff6370"
)


def test_adr_0012_remains_accepted_with_dated_clarification() -> None:
    text = ADR_0012.read_text(encoding="utf-8")
    normalized = " ".join(text.split())
    assert "- Status: Accepted" in text
    assert "Clarification — 2026-07-23 (decision unchanged)" in text
    assert "same point estimate, predictive interval, evidence tier" in normalized
    assert "not a guarantee of conditional coverage" in normalized
    assert "Offline-to-service artifact equivalence" in normalized
    assert "Prospective evidence" in normalized


def test_accepted_adr_0013_is_restored_byte_for_byte() -> None:
    digest = sha256(ADR_0013.read_bytes()).hexdigest()
    assert digest == ACCEPTED_ADR_0013_SHA256


def test_adr_0014_contains_the_new_operational_decisions() -> None:
    text = ADR_0014.read_text(encoding="utf-8")
    normalized = " ".join(text.split())
    assert "- Status: Accepted" in text
    for required in (
        "ABSTAIN_INSUFFICIENT_EVIDENCE",
        "DESCRIPTIVE_REFERENCE_NOT_A_VALIDATED_ESTIMATE",
        "relative-width-severity-provisional.v2",
        "positive-billing-pilot-caab2afe37f66d59.v1",
        "Final paid amount",
        "Invoice-supported actual",
        "At least 30 eligible completed outcomes",
        "At least 10 unique properties",
        "At least 100 eligible completed outcomes",
        "At least 20 unique properties",
        "At least 90 calendar days",
        "do not authorize automatic retraining or promotion",
    ):
        assert required in normalized
