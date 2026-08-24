"""Leakage-safe four-arm evaluation for normalization-v2 candidates."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING
import hashlib
import json
from datetime import date
from math import ceil
import re
from typing import Any, Iterable, Literal, Mapping

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, field_validator, model_validator


EVALUATION_SCHEMA_VERSION = "normalization-v2-evaluation.v2"
SPLIT_POLICY_VERSION = "normalization-connected-identities-and-future-time.v2"
_IDENTITY_COLUMNS = ("property_id", "family_id", "project_id", "vendor_id", "account_id")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
ARM_COLUMNS = {
    "nominal_prediction": "nominal",
    "time_only_prediction": "time_only",
    "market_only_prediction": "market_only",
    "time_market_prediction": "time_plus_market",
}
_REQUIRED_COLUMNS = frozenset(
    {
        "record_id",
        "actual",
        "weight",
        "property_id",
        "family_id",
        "market_id",
        "effective_date",
        *ARM_COLUMNS,
    }
)


class IntervalCalibrationRowV2(BaseModel):
    """One calibration row bound into a controlled interval artifact."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: str
    property_id: str
    family_id: str
    project_id: str | None = None
    vendor_id: str | None = None
    account_id: str | None = None
    actual: Decimal
    prediction: Decimal
    source_artifact_sha256: str

    @field_validator("record_id", "property_id", "family_id")
    @classmethod
    def _required_opaque_id(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized or any(token in normalized for token in ("/", "\\", "..", "@")):
            raise ValueError("calibration identifiers must be nonblank opaque values")
        return normalized

    @field_validator("project_id", "vendor_id", "account_id")
    @classmethod
    def _optional_opaque_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if not normalized:
            return None
        if any(token in normalized for token in ("/", "\\", "..", "@")):
            raise ValueError("calibration identifiers must be opaque values")
        return normalized

    @field_validator("actual", "prediction")
    @classmethod
    def _finite_decimal(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("calibration values must be finite")
        return value

    @field_validator("source_artifact_sha256")
    @classmethod
    def _valid_hash(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not _SHA256_PATTERN.fullmatch(normalized):
            raise ValueError("source_artifact_sha256 must be a SHA-256 digest")
        return normalized


class IntervalCalibrationArtifactV2(BaseModel):
    """Controlled absolute-residual calibration output with content hash."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["normalization-interval-calibration.v2"] = (
        "normalization-interval-calibration.v2"
    )
    builder_version: Literal["normalization-interval-builder.v1"] = (
        "normalization-interval-builder.v1"
    )
    arm: Literal["nominal", "time_only", "market_only", "time_plus_market"]
    method: Literal["held_out_absolute_residual_quantile"] = (
        "held_out_absolute_residual_quantile"
    )
    method_version: Literal["finite_sample_nearest_rank.v1"] = (
        "finite_sample_nearest_rank.v1"
    )
    coverage: Decimal = Decimal("0.9")
    residual_quantile: Decimal = Decimal("0")
    calibration_rows: tuple[IntervalCalibrationRowV2, ...]
    artifact_sha256: str

    @field_validator("coverage")
    @classmethod
    def _valid_coverage(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or not Decimal("0") < value < Decimal("1"):
            raise ValueError("coverage must be finite and strictly between zero and one")
        return value

    @field_validator("residual_quantile")
    @classmethod
    def _valid_quantile(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value < 0:
            raise ValueError("residual_quantile must be finite and nonnegative")
        return value

    @field_validator("artifact_sha256")
    @classmethod
    def _valid_artifact_hash(cls, value: str) -> str:
        normalized = value.strip().casefold()
        if not _SHA256_PATTERN.fullmatch(normalized):
            raise ValueError("artifact_sha256 must be a SHA-256 digest")
        return normalized

    @model_validator(mode="after")
    def _required_support(self) -> "IntervalCalibrationArtifactV2":
        if not self.calibration_rows:
            raise ValueError("interval calibration requires at least one row")
        record_ids = [row.record_id for row in self.calibration_rows]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("calibration record_id values must be unique")
        return self


def build_interval_calibration_artifact(
    frame: pd.DataFrame,
    *,
    arm: str,
    coverage: Decimal = Decimal("0.9"),
) -> IntervalCalibrationArtifactV2:
    """Build the only interval artifact accepted by the four-arm evaluator."""

    reverse_arms = {arm_name: column for column, arm_name in ARM_COLUMNS.items()}
    if arm not in reverse_arms:
        raise ValueError(f"unknown normalization arm: {arm}")
    prediction_column = reverse_arms[arm]
    required = {
        "record_id",
        "actual",
        "property_id",
        "family_id",
        "source_artifact_sha256",
        prediction_column,
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"interval calibration missing columns: {missing}")
    if frame.empty:
        raise ValueError("interval calibration frame cannot be empty")
    if frame["record_id"].astype(str).duplicated().any():
        raise ValueError("calibration record_id must be unique")

    rows: list[IntervalCalibrationRowV2] = []
    for row in frame.to_dict("records"):
        rows.append(
            IntervalCalibrationRowV2(
                record_id=str(row["record_id"]),
                property_id=str(row["property_id"]),
                family_id=str(row["family_id"]),
                project_id=_optional_identity(row.get("project_id")),
                vendor_id=_optional_identity(row.get("vendor_id")),
                account_id=_optional_identity(row.get("account_id")),
                actual=_finite_decimal(row["actual"], "actual"),
                prediction=_finite_decimal(row[prediction_column], prediction_column),
                source_artifact_sha256=str(row["source_artifact_sha256"]),
            )
        )
    ordered_rows = tuple(sorted(rows, key=lambda row: row.record_id))
    quantile = _calibration_quantile(ordered_rows, coverage=coverage)
    provisional = IntervalCalibrationArtifactV2(
        arm=arm,
        coverage=coverage,
        residual_quantile=quantile,
        calibration_rows=ordered_rows,
        artifact_sha256="0" * 64,
    )
    return provisional.model_copy(update={"artifact_sha256": _artifact_digest(provisional)})


def validate_interval_calibration_artifact(
    artifact: IntervalCalibrationArtifactV2 | Mapping[str, Any],
) -> IntervalCalibrationArtifactV2:
    """Verify controlled schema, fitted quantile, and canonical content hash."""

    validated = (
        artifact
        if isinstance(artifact, IntervalCalibrationArtifactV2)
        else IntervalCalibrationArtifactV2.model_validate(artifact)
    )
    expected_quantile = _calibration_quantile(
        validated.calibration_rows, coverage=validated.coverage
    )
    if validated.residual_quantile != expected_quantile:
        raise ValueError("interval calibration residual quantile is not reproducible")
    if validated.artifact_sha256 != _artifact_digest(validated):
        raise ValueError("interval calibration artifact SHA-256 does not match content")
    return validated


def assign_leakage_safe_splits(
    frame: pd.DataFrame,
    *,
    future_cutoff: date,
    holdout_fraction: float = 0.2,
) -> pd.DataFrame:
    """Assign connected identity groups and an explicit future holdout.

    Property, family, and optional project/vendor/account identifiers form a
    graph. Holding out whole connected components prevents any present identity
    from crossing train/test.
    """

    _require_columns(frame)
    if not 0 < holdout_fraction < 1:
        raise ValueError("holdout_fraction must be strictly between zero and one")
    if frame["record_id"].astype(str).duplicated().any():
        raise ValueError("record_id must be unique")
    if frame[["property_id", "family_id"]].isna().any().any():
        raise ValueError("property_id and family_id are required for leakage-safe splits")
    result = frame.copy()
    group_ids, group_roles = _group_assignments(result, holdout_fraction=holdout_fraction)
    result["evaluation_group_id"] = group_ids
    result["group_split_role"] = group_roles
    effective = pd.to_datetime(result["effective_date"], errors="raise").dt.date
    result["effective_date"] = effective
    result["future_time_role"] = _time_roles(
        result, cutoff=future_cutoff
    )
    result.attrs["split_policy_version"] = SPLIT_POLICY_VERSION
    result.attrs["future_cutoff"] = future_cutoff.isoformat()
    return result


def evaluate_normalization_arms(
    frame: pd.DataFrame,
    *,
    future_cutoff: date,
    group_holdout_fraction: float = 0.2,
    rolling_cutoffs: Iterable[date] = (),
    interval_calibration_artifacts_by_arm: Mapping[
        str, IntervalCalibrationArtifactV2 | Mapping[str, Any]
    ] | None = None,
) -> dict[str, Any]:
    """Compare four arms after recomputing every split from raw identities."""

    _require_columns(frame)
    if frame["record_id"].astype(str).duplicated().any():
        raise ValueError("record_id must be unique")
    evaluated = frame.copy()
    evaluated["effective_date"] = pd.to_datetime(
        evaluated["effective_date"], errors="raise"
    ).dt.date
    group_ids, group_roles = _group_assignments(
        evaluated, holdout_fraction=group_holdout_fraction
    )
    future_roles = _time_roles(evaluated, cutoff=future_cutoff)
    _verify_declared_assignment(evaluated, "group_split_role", group_roles)
    _verify_declared_assignment(evaluated, "future_time_role", future_roles)
    if "evaluation_group_id" in evaluated:
        _verify_declared_assignment(evaluated, "evaluation_group_id", group_ids)
    evaluated["evaluation_group_id"] = group_ids
    evaluated["group_split_role"] = group_roles
    evaluated["future_time_role"] = future_roles
    _assert_no_group_role_leakage(evaluated, role_column="group_split_role")
    _assert_no_group_role_leakage(evaluated, role_column="future_time_role")

    calibration_artifacts = {
        arm: (
            validate_interval_calibration_artifact(value)
        )
        for arm, value in (interval_calibration_artifacts_by_arm or {}).items()
    }
    unknown_arms = sorted(set(calibration_artifacts) - set(ARM_COLUMNS.values()))
    if unknown_arms:
        raise ValueError(f"interval calibration has unknown arms: {unknown_arms}")
    for arm, artifact in calibration_artifacts.items():
        if artifact.arm != arm:
            raise ValueError("interval calibration artifact arm key mismatch")

    numeric = evaluated[["actual", "weight", *ARM_COLUMNS]].apply(
        pd.to_numeric, errors="coerce"
    )
    weights = numeric["weight"]
    if ((weights <= 0) & weights.notna()).any():
        raise ValueError("weights must be positive")

    cutoffs = tuple(sorted(set(rolling_cutoffs)))
    split_roles: list[tuple[str, pd.Series]] = [
        ("group_holdout", group_roles),
        ("future_time", future_roles),
    ]
    for cutoff in cutoffs:
        split_roles.append(
            (f"rolling_future_{cutoff.isoformat()}", _time_roles(evaluated, cutoff=cutoff))
        )

    splits: dict[str, Any] = {}
    for split_name, roles in split_roles:
        candidate_mask = roles.eq("test")
        candidate = evaluated.loc[candidate_mask].copy()
        candidate_numeric = numeric.loc[candidate_mask]
        finite = pd.DataFrame(
            np.isfinite(candidate_numeric.to_numpy(dtype=float)),
            columns=candidate_numeric.columns,
            index=candidate_numeric.index,
        )
        common_mask = finite.all(axis=1) & candidate_numeric["weight"].gt(0)
        common = candidate.loc[common_mask]
        common_numeric = candidate_numeric.loc[common_mask]
        record_ids = sorted(common["record_id"].astype(str))
        membership_hash = hashlib.sha256(
            "\n".join(record_ids).encode("utf-8")
        ).hexdigest()

        arms: dict[str, Any] = {}
        for column, arm_name in ARM_COLUMNS.items():
            metrics = _metrics(
                common_numeric["actual"].to_numpy(dtype=float),
                common_numeric[column].to_numpy(dtype=float),
                common_numeric["weight"].to_numpy(dtype=float),
            )
            calibration_artifact = calibration_artifacts.get(arm_name)
            metrics["interval_coverage"] = _interval_coverage(
                common,
                actual=common_numeric["actual"],
                prediction_column=column,
                artifact=calibration_artifact,
            )
            metrics["interval_status"] = (
                "genuine_interval_available"
                if metrics["interval_coverage"] is not None
                else "not_available_not_imputed"
            )
            metrics["interval_calibration_provenance"] = (
                {
                    "artifact_sha256": calibration_artifact.artifact_sha256,
                    "calibration_rows": len(calibration_artifact.calibration_rows),
                    "method_version": calibration_artifact.method_version,
                }
                if metrics["interval_coverage"] is not None
                and calibration_artifact is not None
                else None
            )
            arms[arm_name] = metrics

        split_result = {
            "candidate_rows": int(len(candidate)),
            "excluded_group_leakage_rows": int(
                roles.eq("excluded_group_leakage").sum()
            ),
            "identical_eligible_rows": int(len(common)),
            "abstained_or_incomplete_rows": int(len(candidate) - len(common)),
            "abstention_rate": (
                float((len(candidate) - len(common)) / len(candidate))
                if len(candidate)
                else None
            ),
            "missingness_by_arm": {
                column: int((~finite[column]).sum()) for column in ARM_COLUMNS
            },
            "membership_sha256_by_arm": {
                column: membership_hash for column in ARM_COLUMNS
            },
            "split_assignment_sha256": _assignment_hash(evaluated, roles),
            "support": _support(common),
            "arms": arms,
        }
        splits[split_name] = split_result

    blockers = [
        "normalization_candidates_not_bound_to_a_reviewed_promotion_record",
        "normalization_stage_cannot_promote_production_serving",
    ]
    if any(split["identical_eligible_rows"] == 0 for split in splits.values()):
        blockers.append("insufficient_identical_four_arm_holdout_evidence")
    return {
        "schema_version": EVALUATION_SCHEMA_VERSION,
        "split_policy_version": str(
            SPLIT_POLICY_VERSION
        ),
        "group_holdout_fraction": group_holdout_fraction,
        "future_cutoff": future_cutoff.isoformat(),
        "arm_definitions": dict(ARM_COLUMNS),
        "rolling_future_cutoffs": [cutoff.isoformat() for cutoff in cutoffs],
        "splits": splits,
        "promotion": {
            "decision": "not_promoted",
            "automatic_promotion_allowed": False,
            "production_serving_changed": False,
            "blockers": sorted(blockers),
        },
    }


def canonical_evaluation_bytes(payload: dict[str, Any]) -> bytes:
    """Serialize one evaluation result deterministically."""

    return (
        json.dumps(payload, allow_nan=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _metrics(actual: np.ndarray, predicted: np.ndarray, weights: np.ndarray) -> dict[str, Any]:
    if len(actual) == 0:
        return {
            "n": 0,
            "mae": None,
            "weighted_mae": None,
            "signed_bias": None,
            "underestimation_rate": None,
            "p90_absolute_error": None,
            "p95_absolute_error": None,
            "central_mae": None,
            "p90_tail_mae": None,
            "p95_tail_mae": None,
        }
    signed = predicted - actual
    absolute = np.abs(signed)
    actual_p90 = float(np.quantile(actual, 0.90))
    actual_p95 = float(np.quantile(actual, 0.95))
    central = actual < actual_p90
    p90_tail = actual >= actual_p90
    p95_tail = actual >= actual_p95
    return {
        "n": int(len(actual)),
        "mae": float(absolute.mean()),
        "weighted_mae": float(np.average(absolute, weights=weights)),
        "signed_bias": float(signed.mean()),
        "underestimation_rate": float(np.mean(predicted < actual)),
        "p90_absolute_error": float(np.quantile(absolute, 0.90)),
        "p95_absolute_error": float(np.quantile(absolute, 0.95)),
        "central_mae": _masked_mean(absolute, central),
        "p90_tail_mae": _masked_mean(absolute, p90_tail),
        "p95_tail_mae": _masked_mean(absolute, p95_tail),
    }


def _masked_mean(values: np.ndarray, mask: np.ndarray) -> float | None:
    return float(values[mask].mean()) if mask.any() else None


def _interval_coverage(
    frame: pd.DataFrame,
    *,
    actual: pd.Series,
    prediction_column: str,
    artifact: IntervalCalibrationArtifactV2 | None,
) -> float | None:
    prefix = prediction_column.removesuffix("_prediction")
    low_column, high_column = f"{prefix}_interval_low", f"{prefix}_interval_high"
    status_column = f"{prefix}_interval_status"
    if (
        low_column not in frame
        or high_column not in frame
        or status_column not in frame
        or frame.empty
        or artifact is None
    ):
        return None
    if not frame[status_column].eq("calibrated_held_out").all():
        return None
    _assert_disjoint_calibration(frame, artifact)
    low = pd.to_numeric(frame[low_column], errors="coerce")
    high = pd.to_numeric(frame[high_column], errors="coerce")
    valid = (
        low.notna()
        & high.notna()
        & np.isfinite(low)
        & np.isfinite(high)
        & (low <= high)
    )
    if not valid.all():
        return None
    prediction = pd.to_numeric(frame[prediction_column], errors="coerce")
    quantile = float(artifact.residual_quantile)
    if not (
        np.allclose(low.to_numpy(dtype=float), prediction.to_numpy(dtype=float) - quantile)
        and np.allclose(
            high.to_numpy(dtype=float), prediction.to_numpy(dtype=float) + quantile
        )
    ):
        raise ValueError(
            "interval bounds do not match the verified calibration artifact"
        )
    return float(((actual >= low) & (actual <= high)).mean())


def _support(frame: pd.DataFrame) -> dict[str, int]:
    support = {
        "rows": int(len(frame)),
        "independent_properties": int(frame["property_id"].nunique()),
        "independent_families": int(frame["family_id"].nunique()),
        "independent_markets": int(frame["market_id"].nunique()),
    }
    for optional in ("account_id", "vendor_id", "project_id"):
        if optional in frame:
            support[f"independent_{optional.removesuffix('_id')}s"] = int(
                frame[optional].nunique()
            )
    return support


def _optional_identity(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    normalized = str(value).strip()
    return normalized or None


def _finite_decimal(value: Any, field_name: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be numeric, not boolean")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a decimal") from exc
    if not parsed.is_finite():
        raise ValueError(f"{field_name} must be finite")
    return parsed


def _calibration_quantile(
    rows: tuple[IntervalCalibrationRowV2, ...],
    *,
    coverage: Decimal,
) -> Decimal:
    if not rows:
        raise ValueError("interval calibration requires at least one row")
    errors = sorted(abs(row.prediction - row.actual) for row in rows)
    rank = int(
        (coverage * Decimal(len(rows) + 1)).to_integral_value(rounding=ROUND_CEILING)
    ) - 1
    return errors[min(len(errors) - 1, max(0, rank))]


def _artifact_digest(artifact: IntervalCalibrationArtifactV2) -> str:
    payload = artifact.model_dump(mode="json", exclude={"artifact_sha256"})
    return hashlib.sha256(
        json.dumps(payload, allow_nan=False, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
    ).hexdigest()


def _group_assignments(
    frame: pd.DataFrame,
    *,
    holdout_fraction: float,
) -> tuple[pd.Series, pd.Series]:
    """Return deterministic connected-component identifiers and roles."""

    if not 0 < holdout_fraction < 1:
        raise ValueError("holdout_fraction must be strictly between zero and one")
    if frame[["property_id", "family_id"]].isna().any().any():
        raise ValueError("property_id and family_id are required for leakage-safe splits")
    if any(
        not str(value).strip()
        for column in ("property_id", "family_id")
        for value in frame[column]
    ):
        raise ValueError("property_id and family_id cannot be blank")

    parent: dict[str, str] = {}

    def find(value: str) -> str:
        parent.setdefault(value, value)
        if parent[value] != value:
            parent[value] = find(parent[value])
        return parent[value]

    def union(left: str, right: str) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            low, high = sorted((left_root, right_root))
            parent[high] = low

    row_keys: list[tuple[str, ...]] = []
    for _, row in frame.iterrows():
        keys = tuple(_row_identity_keys(row, frame.columns))
        if keys:
            for key in keys:
                find(key)
            for key in keys[1:]:
                union(keys[0], key)
        row_keys.append(keys)

    component_members: dict[str, set[str]] = {}
    for key in parent:
        component_members.setdefault(find(key), set()).add(key)
    component_ids = {
        root: hashlib.sha256("\n".join(sorted(members)).encode("utf-8")).hexdigest()
        for root, members in component_members.items()
    }
    ordered = sorted(component_ids, key=lambda root: component_ids[root])
    if len(ordered) < 2 and len(frame):
        raise ValueError(
            "group holdout requires at least two disconnected identity components"
        )
    test_count = (
        min(len(ordered) - 1, max(1, ceil(len(ordered) * holdout_fraction)))
        if ordered
        else 0
    )
    test_roots = set(ordered[:test_count])
    roots = [find(keys[0]) for keys in row_keys]
    group_ids = pd.Series(
        [component_ids[root] for root in roots], index=frame.index, dtype="string"
    )
    roles = pd.Series(
        ["test" if root in test_roots else "train" for root in roots],
        index=frame.index,
        dtype="string",
    )
    return group_ids, roles


def _row_identity_keys(row: pd.Series, columns: Iterable[str]) -> list[str]:
    keys: list[str] = []
    available = set(columns)
    for column in _IDENTITY_COLUMNS:
        if column not in available:
            continue
        value = row[column]
        if pd.isna(value) or not str(value).strip():
            continue
        keys.append(f"{column}:{str(value).strip()}")
    return keys


def _verify_declared_assignment(
    frame: pd.DataFrame,
    column: str,
    computed: pd.Series,
) -> None:
    if column not in frame:
        return
    declared = frame[column].astype("string")
    mismatch = ~(declared.fillna("<missing>") == computed.fillna("<missing>"))
    if mismatch.any():
        raise ValueError(
            f"declared {column} differs from deterministic split policy"
        )


def _assignment_hash(frame: pd.DataFrame, roles: pd.Series) -> str:
    assignments = sorted(
        f"{record_id}:{role}"
        for record_id, role in zip(frame["record_id"].astype(str), roles.astype(str))
    )
    return hashlib.sha256("\n".join(assignments).encode("utf-8")).hexdigest()


def _assert_disjoint_calibration(
    frame: pd.DataFrame,
    artifact: IntervalCalibrationArtifactV2,
) -> None:
    rows = artifact.calibration_rows
    comparisons = {
        "record_id": tuple(row.record_id for row in rows),
        "property_id": tuple(row.property_id for row in rows),
        "family_id": tuple(row.family_id for row in rows),
        "project_id": tuple(row.project_id for row in rows if row.project_id),
        "vendor_id": tuple(row.vendor_id for row in rows if row.vendor_id),
        "account_id": tuple(row.account_id for row in rows if row.account_id),
    }
    for column, calibration_ids in comparisons.items():
        if column not in frame or not calibration_ids:
            continue
        evaluated = {
            str(value).strip()
            for value in frame[column]
            if not pd.isna(value) and str(value).strip()
        }
        overlap = evaluated & set(calibration_ids)
        if overlap:
            raise ValueError(
                f"interval calibration {column} overlaps evaluated holdout"
            )


def _time_roles(frame: pd.DataFrame, *, cutoff: date) -> pd.Series:
    effective = pd.to_datetime(frame["effective_date"], errors="raise").dt.date
    before = effective < cutoff
    roles = pd.Series("train", index=frame.index, dtype="string")
    future = ~before
    repeats = pd.Series(False, index=frame.index)
    for identity in _IDENTITY_COLUMNS:
        if identity not in frame:
            continue
        normalized = frame[identity].astype("string").str.strip()
        training = set(normalized.loc[before].dropna()) - {""}
        repeats |= normalized.isin(training)
    roles.loc[future & ~repeats] = "test"
    roles.loc[future & repeats] = "excluded_group_leakage"
    return roles


def _assert_no_group_role_leakage(
    frame: pd.DataFrame,
    *,
    role_column: str,
) -> None:
    active = frame[role_column].isin({"train", "test"})
    for identity in _IDENTITY_COLUMNS:
        if identity not in frame:
            continue
        subset = frame.loc[active & frame[identity].notna()]
        subset = subset.loc[subset[identity].astype(str).str.strip().ne("")]
        roles = subset.groupby(identity)[role_column].nunique()
        if len(roles) and int(roles.max()) > 1:
            raise ValueError(
                f"{identity} crosses train/test in {role_column}"
            )


def _require_columns(frame: pd.DataFrame) -> None:
    missing = sorted(_REQUIRED_COLUMNS - set(frame.columns))
    if missing:
        raise ValueError(f"normalization evaluation missing columns: {missing}")


__all__ = [
    "ARM_COLUMNS",
    "EVALUATION_SCHEMA_VERSION",
    "SPLIT_POLICY_VERSION",
    "IntervalCalibrationArtifactV2",
    "IntervalCalibrationRowV2",
    "assign_leakage_safe_splits",
    "build_interval_calibration_artifact",
    "canonical_evaluation_bytes",
    "evaluate_normalization_arms",
    "validate_interval_calibration_artifact",
]
