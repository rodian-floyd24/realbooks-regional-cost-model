"""Regression tests for additive scope-governance v2."""

from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError

from realbooks_cost_model.pricing.scope_governance_v2 import (
    CompatibilityResultV2,
    EMPTY_SCOPE_DECISION_SET_SHA256,
    SCOPE_DECISION_SET_SHA256_ENV,
    ScopeDisposition,
    ScopeDecisionCompilationV2,
    ScopeGovernanceError,
    assess_evidence_quorum,
    audit_scope_decision_bindings_v2,
    build_scope_review_queue_v2,
    compile_scope_decisions_v2 as _compile_scope_decisions_v2,
    dependent_artifacts,
    finalize_scope_decision,
    load_scope_decision_ledger_v2,
    load_quorum_policy,
    resolve_family_binding_v2,
    review_queue_jsonl_bytes,
    scope_compilation_json_bytes,
    trusted_scope_decision_set_sha256,
    validate_review_record_integrity,
    validate_scope_governance_contract,
    validate_scope_state_ledger_binding_v2,
)


AS_OF = datetime(2026, 8, 24, 12, tzinfo=timezone.utc)


def _decision_set_sha256(
    decisions: list[object] | tuple[object, ...],
) -> str:
    """Create a test authorization digest before invoking the compiler."""

    hashes = sorted(
        str(
            getattr(decision, "decision_sha256", None)
            or decision["decision_sha256"]  # type: ignore[index]
        )
        for decision in decisions
    )
    return hashlib.sha256("\n".join(hashes).encode("utf-8")).hexdigest()


def compile_scope_decisions_v2(
    queue: object,
    decisions: object,
    *,
    trusted_decision_set_sha256: str | None = None,
    **kwargs: object,
) -> ScopeDecisionCompilationV2:
    """Test helper that keeps authorization outside the production compiler."""

    decision_tuple = tuple(decisions)  # type: ignore[arg-type]
    trusted = trusted_decision_set_sha256 or _decision_set_sha256(decision_tuple)
    return _compile_scope_decisions_v2(
        queue,  # type: ignore[arg-type]
        decision_tuple,
        trusted_decision_set_sha256=trusted,
        **kwargs,  # type: ignore[arg-type]
    )


def test_current_decision_set_trust_is_external_and_fails_closed(
    tmp_path: Path,
) -> None:
    assert trusted_scope_decision_set_sha256({}) == (
        EMPTY_SCOPE_DECISION_SET_SHA256
    )
    trusted_nonempty = "a" * 64
    assert trusted_scope_decision_set_sha256(
        {SCOPE_DECISION_SET_SHA256_ENV: trusted_nonempty.upper()}
    ) == trusted_nonempty
    with pytest.raises(ScopeGovernanceError, match="missing for the trusted"):
        load_scope_decision_ledger_v2(
            tmp_path / "missing.jsonl",
            trusted_decision_set_sha256=trusted_nonempty,
        )
    with pytest.raises(ScopeGovernanceError, match="SHA-256 is invalid"):
        trusted_scope_decision_set_sha256(
            {SCOPE_DECISION_SET_SHA256_ENV: "not-a-digest"}
        )


def _rehash_compilation_payload(payload: dict[str, object]) -> None:
    """Recompute the public compilation digest after a test-only mutation."""

    canonical = deepcopy(payload)
    canonical.pop("compilation_sha256", None)
    payload["compilation_sha256"] = hashlib.sha256(
        json.dumps(
            canonical,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _rehash_decision_payload(payload: dict[str, object]) -> None:
    """Recompute one reviewed-decision digest after a test-only mutation."""

    canonical = deepcopy(payload)
    canonical.pop("decision_sha256", None)
    payload["decision_sha256"] = hashlib.sha256(
        json.dumps(
            canonical,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()


def _mapping_row(
    family: str = "family_001",
    *,
    target: str = "flooring__laminate",
    mapping_status: str = "quarantined",
) -> dict[str, object]:
    source_record_id = f"record_{family}"
    source_record_ids_sha256 = hashlib.sha256(
        json.dumps([source_record_id], separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "crosswalk_version": "insurance-job-scope-crosswalk.v1",
        "source_system": "insurance_2026_q2",
        "source_costbook_version": "insurance-2026-q2.v1",
        "source_category_key": f"category_{family}",
        "duplicate_family_id": family,
        "category_normalized": "Laminate flooring",
        "description_normalized": "Install laminate flooring",
        "controlled_unit": "square_foot",
        "work_action": "installation",
        "source_row_count": "1",
        "source_record_ids_sha256": source_record_ids_sha256,
        "target_scope_catalog_version": "faster-freedom-scope-catalog.v2",
        "target_scope_id": target,
        "candidate_scope_ids_json": json.dumps(
            [target, "flooring__engineered_wood"]
        ),
        "candidate_rule_id": "candidate_flooring",
        "candidate_rule_kind": "token_overlap",
        "candidate_count": "2",
        "candidate_score": "0.875",
        "bridge_kind": "direct_unit",
        "unit_bridge_status": "exact",
        "action_bridge_status": "compatible",
        "mapping_status": mapping_status,
        "review_reason_codes_json": json.dumps(["human_signoff_required"]),
        "effective_from": "2026-08-19",
        "effective_to": "",
        "source_workbook_sha256": "b" * 64,
        "source_adapter_sha256": "c" * 64,
        "target_catalog_sha256": "d" * 64,
    }


def _queue(*rows: dict[str, object]):
    mapping = pd.DataFrame(list(rows) or [_mapping_row()])
    source_rows = pd.DataFrame(
        [
            {
                "duplicate_family_id": row["duplicate_family_id"],
                "source_record_id": f"record_{row['duplicate_family_id']}",
                "category_normalized": row["category_normalized"],
                "description_normalized": row["description_normalized"],
                "controlled_unit": row["controlled_unit"],
                "work_action": row["work_action"],
                "costbook_version": row["source_costbook_version"],
                "source_artifact_sha256": row["source_workbook_sha256"],
                "effective_period": "2026-Q2",
                "material_cost_per_unit": 4.0,
                "labor_cost_per_unit": 6.0,
            }
            for row in mapping.to_dict(orient="records")
        ]
    )
    return build_scope_review_queue_v2(
        mapping,
        source_rows=source_rows,
        actual_source_rows_sha256="c" * 64,
        actual_target_catalog_sha256="d" * 64,
        downstream_artifacts=("canonical", "release"),
    )


def _compatibility(*, exact: bool = True) -> CompatibilityResultV2:
    return CompatibilityResultV2(
        unit_compatible=exact,
        grain_compatible=exact,
        action_compatible=exact,
        component_compatible=exact,
        reason_codes=("reviewed_exact_compatibility",) if exact else ("incompatible",),
    )


def _decision_payload(
    record,
    *,
    decision_id: str = "decision_001",
    disposition: ScopeDisposition = ScopeDisposition.APPROVE,
    target: str | None = "flooring__laminate",
    compatibility: CompatibilityResultV2 | None = None,
    reviewed_at: datetime = AS_OF,
    effective_from: date = date(2026, 8, 19),
    effective_to: date = date(2027, 8, 19),
    supersedes: str | None = None,
    rollback_of: str | None = None,
) -> dict[str, object]:
    return {
        "decision_id": decision_id,
        "source_family_key": record.source_family_key,
        "source_variant_key": record.source_variant_key,
        "queue_record_sha256": record.queue_record_sha256,
        "disposition": disposition,
        "target_scope_id": target,
        "reviewer_id": "reviewer_private_001",
        "reviewed_at": reviewed_at,
        "rationale": "Reviewed exact source and target semantics.",
        "reason_codes": ["manual_semantic_review_complete"],
        "compatibility": compatibility or _compatibility(),
        "effective_from": effective_from,
        "effective_to": effective_to,
        "source_costbook_version": record.source_costbook_version,
        "source_artifact_sha256": record.source_artifact_sha256,
        "source_adapter_sha256": record.source_adapter_sha256,
        "target_catalog_version": record.target_catalog_version,
        "target_catalog_sha256": record.target_catalog_sha256,
        "supersedes_decision_id": supersedes,
        "rollback_of_decision_id": rollback_of,
        "status": "final",
    }


def test_review_queue_is_deterministic_hash_bound_and_does_not_mutate_inputs() -> None:
    rows = [_mapping_row("family_002"), _mapping_row("family_001")]
    mapping = pd.DataFrame(rows)
    original = mapping.copy(deep=True)

    first = build_scope_review_queue_v2(mapping, downstream_artifacts=("release",))
    second = build_scope_review_queue_v2(
        mapping.iloc[::-1].reset_index(drop=True),
        downstream_artifacts=("release",),
    )

    assert review_queue_jsonl_bytes(first) == review_queue_jsonl_bytes(second)
    assert [item.source_family_key for item in first] == ["family_001", "family_002"]
    assert all(item.source_effective_from == date(2026, 4, 1) for item in first)
    assert all(item.effective_from == date(2026, 8, 19) for item in first)
    with_prior = build_scope_review_queue_v2(
        mapping,
        downstream_artifacts=("release",),
        prior_decisions_by_family={"family_001": ("decision_001",)},
    )
    assert with_prior[0].prior_decision_ids == ("decision_001",)
    assert with_prior[0].queue_record_sha256 == first[0].queue_record_sha256
    pd.testing.assert_frame_equal(mapping, original)
    tampered = first[0].model_copy(update={"controlled_unit": "job"})
    with pytest.raises(ScopeGovernanceError, match="does not match"):
        validate_review_record_integrity(tampered)


def test_queue_rejects_duplicate_or_unseen_family_shapes() -> None:
    with pytest.raises(ScopeGovernanceError, match="unique"):
        _queue(_mapping_row(), _mapping_row())
    malformed = _mapping_row()
    del malformed["source_adapter_sha256"]
    with pytest.raises(ScopeGovernanceError, match="missing columns"):
        _queue(malformed)


def test_queue_emits_unseen_source_family_without_candidates() -> None:
    base = _mapping_row()
    source = pd.DataFrame(
        [
            {
                "duplicate_family_id": "family_001",
                "source_record_id": "record_family_001",
                "category_normalized": base["category_normalized"],
                "description_normalized": base["description_normalized"],
                "controlled_unit": base["controlled_unit"],
                "work_action": base["work_action"],
                "costbook_version": base["source_costbook_version"],
                "source_artifact_sha256": base["source_workbook_sha256"],
                "effective_period": "2026-Q2",
                "material_cost_per_unit": 4.0,
            },
            {
                "duplicate_family_id": "family_001_extra",
                "source_record_id": "record_extra",
                "category_normalized": "Laminate flooring extra",
                "description_normalized": "Install new laminate family",
                "controlled_unit": "square_foot",
                "work_action": "installation",
                "costbook_version": "insurance-2026-q2.v1",
                "source_artifact_sha256": "b" * 64,
                "effective_period": "2026-Q2",
                "material_cost_per_unit": 5.0,
            },
        ]
    )

    queue = build_scope_review_queue_v2(
        pd.DataFrame([base]),
        source_rows=source,
        actual_source_rows_sha256="c" * 64,
        actual_target_catalog_sha256="d" * 64,
    )

    assert len(queue) == 2
    unseen = next(item for item in queue if item.source_family_key.endswith("extra"))
    assert unseen.proposed_target_scope_id is None
    assert unseen.competing_candidate_scope_ids == ()
    assert "unseen_source_family_requires_review" in unseen.reason_codes


def test_queue_normalizes_source_family_key_dtype_without_losing_semantics() -> None:
    base = _mapping_row("123")
    source = pd.DataFrame(
        [
            {
                "duplicate_family_id": 123,
                "source_record_id": "record_123",
                "category_normalized": base["category_normalized"],
                "description_normalized": base["description_normalized"],
                "controlled_unit": base["controlled_unit"],
                "work_action": base["work_action"],
                "costbook_version": base["source_costbook_version"],
                "source_artifact_sha256": base["source_workbook_sha256"],
                "effective_period": "2026-Q2",
                "material_cost_per_unit": 4.0,
            }
        ]
    )

    record = build_scope_review_queue_v2(
        pd.DataFrame([base]),
        source_rows=source,
        actual_source_rows_sha256="c" * 64,
        actual_target_catalog_sha256="d" * 64,
    )[0]

    assert record.source_family_key == "123"
    assert record.component_kind == "material"


def test_exact_approval_changes_only_the_governed_family() -> None:
    queue = _queue(_mapping_row("family_001"), _mapping_row("family_002"))
    decision = finalize_scope_decision(_decision_payload(queue[0]))
    compiled = compile_scope_decisions_v2(queue, [decision], as_of=AS_OF)

    assert compiled.active_exact_mappings == {
        queue[0].queue_record_sha256: "flooring__laminate"
    }
    assert compiled.automatic_rebuild_allowed is False
    assert compiled.automatic_production_promotion_allowed is False
    untouched = resolve_family_binding_v2(
        queue[1],
        compiled,
        source_variant_key=queue[1].source_variant_key,
        source_costbook_version=queue[1].source_costbook_version,
        source_artifact_sha256=queue[1].source_artifact_sha256,
        controlled_unit=queue[1].controlled_unit,
        work_action=queue[1].work_action,
        trusted_previous_decision_set_sha256=None,
        trusted_decision_set_sha256=_decision_set_sha256([decision]),
    )
    assert untouched.eligible is False
    assert untouched.reason_codes == ("no_active_exact_decision",)


def test_approval_cannot_override_immutable_bridge_incompatibility() -> None:
    incompatible = _mapping_row()
    incompatible["unit_bridge_status"] = "incompatible"
    incompatible["action_bridge_status"] = "incompatible"
    incompatible["bridge_kind"] = "assembly_required"
    record = _queue(incompatible)[0]
    decision = finalize_scope_decision(_decision_payload(record))

    with pytest.raises(
        ScopeGovernanceError,
        match="approve contradicts immutable queue compatibility",
    ):
        compile_scope_decisions_v2([record], [decision], as_of=AS_OF)


def test_compiled_binding_cannot_resolve_a_separately_built_new_variant() -> None:
    old_record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(old_record))
    compilation = compile_scope_decisions_v2(
        [old_record], [decision], as_of=AS_OF
    )
    changed = _mapping_row()
    changed["source_costbook_version"] = "insurance-2026-q3.v1"
    changed["source_workbook_sha256"] = "e" * 64
    new_record = build_scope_review_queue_v2(pd.DataFrame([changed]))[0]

    result = resolve_family_binding_v2(
        new_record,
        compilation,
        source_variant_key=new_record.source_variant_key,
        source_costbook_version=new_record.source_costbook_version,
        source_artifact_sha256=new_record.source_artifact_sha256,
        controlled_unit=new_record.controlled_unit,
        work_action=new_record.work_action,
        trusted_previous_decision_set_sha256=None,
        trusted_decision_set_sha256=_decision_set_sha256([decision]),
    )

    assert result.eligible is False
    assert result.mapped_target_scope_id is None
    assert result.reason_codes == ("no_active_exact_decision",)


def test_compiler_bytes_are_deterministic_without_discarding_decision_identity() -> None:
    queue = _queue(_mapping_row("family_001"), _mapping_row("family_002"))
    first = finalize_scope_decision(_decision_payload(queue[0]))
    second = finalize_scope_decision(
        _decision_payload(queue[1], decision_id="decision_002")
    )

    compiled_a = compile_scope_decisions_v2(queue, [second, first], as_of=AS_OF)
    compiled_b = compile_scope_decisions_v2(
        tuple(reversed(queue)), [first, second], as_of=AS_OF
    )

    assert scope_compilation_json_bytes(compiled_a) == scope_compilation_json_bytes(
        compiled_b
    )
    serialized = scope_compilation_json_bytes(compiled_a).decode("utf-8")
    assert "decision_001" in serialized
    assert "decision_002" in serialized
    assert AS_OF.isoformat().replace("+00:00", "Z") in serialized


def test_serialized_compilation_cannot_redirect_a_reviewed_target() -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    compiled = compile_scope_decisions_v2([record], [decision], as_of=AS_OF)
    payload = json.loads(scope_compilation_json_bytes(compiled))
    binding_id = record.queue_record_sha256

    payload["active_exact_mappings"][binding_id] = "controlled:forged"
    payload["active_exact_bindings"][binding_id]["target_scope_id"] = (
        "controlled:forged"
    )

    with pytest.raises(ValidationError, match="compilation|reviewed decision"):
        ScopeDecisionCompilationV2.model_validate(
            payload,
            context={
                "trusted_previous_decision_set_sha256": None,
                "trusted_decision_set_sha256": compiled.decision_set_sha256,
            },
        )


def test_coherent_current_decision_rewrite_requires_external_trust_and_candidates() -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    compiled = compile_scope_decisions_v2([record], [decision], as_of=AS_OF)
    trusted_current = _decision_set_sha256([decision])
    binding_id = record.queue_record_sha256
    payload = json.loads(scope_compilation_json_bytes(compiled))
    reviewed = payload["decisions"][0]["reviewed_decision"]

    reviewed["target_scope_id"] = "flooring__engineered_wood"
    _rehash_decision_payload(reviewed)
    payload["decisions"][0]["target_scope_id"] = "flooring__engineered_wood"
    payload["active_exact_mappings"][binding_id] = "flooring__engineered_wood"
    payload["active_exact_bindings"][binding_id]["target_scope_id"] = (
        "flooring__engineered_wood"
    )
    payload["active_exact_bindings"][binding_id]["decision_sha256"] = reviewed[
        "decision_sha256"
    ]
    payload["decision_set_sha256"] = hashlib.sha256(
        reviewed["decision_sha256"].encode("utf-8")
    ).hexdigest()
    _rehash_compilation_payload(payload)

    with pytest.raises(ValidationError, match="trusted current decision set"):
        ScopeDecisionCompilationV2.model_validate(
            payload,
            context={
                "trusted_previous_decision_set_sha256": None,
                "trusted_decision_set_sha256": trusted_current,
            },
        )

    rewritten_decision = finalize_scope_decision(
        _decision_payload(record, target="flooring__engineered_wood")
    )
    with pytest.raises(
        ScopeGovernanceError,
        match="trusted current decision set",
    ):
        _compile_scope_decisions_v2(
            [record],
            [rewritten_decision],
            as_of=AS_OF,
            trusted_decision_set_sha256=trusted_current,
        )


def test_compilation_maps_are_deeply_immutable_and_resolver_revalidates() -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    compiled = compile_scope_decisions_v2([record], [decision], as_of=AS_OF)
    binding_id = record.queue_record_sha256

    with pytest.raises(TypeError, match="immutable"):
        compiled.active_exact_mappings[binding_id] = "controlled:forged"

    forged_binding = compiled.active_exact_bindings[binding_id].model_copy(
        update={"target_scope_id": "controlled:forged"}
    )
    forged = compiled.model_copy(
        update={
            "active_exact_mappings": {binding_id: "controlled:forged"},
            "active_exact_bindings": {binding_id: forged_binding},
        }
    )
    with pytest.raises(ScopeGovernanceError, match="compilation integrity"):
        resolve_family_binding_v2(
            record,
            forged,
            source_variant_key=record.source_variant_key,
            source_costbook_version=record.source_costbook_version,
            source_artifact_sha256=record.source_artifact_sha256,
            controlled_unit=record.controlled_unit,
            work_action=record.work_action,
            trusted_previous_decision_set_sha256=None,
            trusted_decision_set_sha256=_decision_set_sha256([decision]),
        )


def test_compilation_revalidation_rejects_conflicting_active_decisions() -> None:
    record = _queue()[0]
    first = finalize_scope_decision(_decision_payload(record))
    second = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            target="flooring__engineered_wood",
        )
    )
    trusted_current = _decision_set_sha256([first, second])
    first_compilation = compile_scope_decisions_v2(
        [record], [first], as_of=AS_OF
    )
    second_compilation = compile_scope_decisions_v2(
        [record], [second], as_of=AS_OF
    )
    binding_id = record.queue_record_sha256
    payload = json.loads(scope_compilation_json_bytes(first_compilation))
    payload["decisions"] = [
        first_compilation.decisions[0].model_dump(mode="json"),
        second_compilation.decisions[0].model_dump(mode="json"),
    ]
    payload["decision_set_sha256"] = hashlib.sha256(
        "\n".join(sorted((first.decision_sha256, second.decision_sha256))).encode(
            "utf-8"
        )
    ).hexdigest()
    payload["active_exact_mappings"] = {
        binding_id: "flooring__engineered_wood"
    }
    payload["active_exact_bindings"] = {
        binding_id: second_compilation.active_exact_bindings[
            binding_id
        ].model_dump(mode="json")
    }
    _rehash_compilation_payload(payload)

    with pytest.raises(ValidationError, match="supersession|conflicting active"):
        ScopeDecisionCompilationV2.model_validate(
            payload,
            context={
                "trusted_previous_decision_set_sha256": None,
                "trusted_decision_set_sha256": trusted_current,
            },
        )

    forged = first_compilation.model_copy(
        update={
            "decisions": (
                first_compilation.decisions[0],
                second_compilation.decisions[0],
            ),
            "decision_set_sha256": payload["decision_set_sha256"],
            "active_exact_mappings": payload["active_exact_mappings"],
            "active_exact_bindings": {
                binding_id: second_compilation.active_exact_bindings[binding_id]
            },
            "compilation_sha256": payload["compilation_sha256"],
        }
    )
    with pytest.raises(ScopeGovernanceError, match="compilation integrity"):
        resolve_family_binding_v2(
            record,
            forged,
            source_variant_key=record.source_variant_key,
            source_costbook_version=record.source_costbook_version,
            source_artifact_sha256=record.source_artifact_sha256,
            controlled_unit=record.controlled_unit,
            work_action=record.work_action,
            trusted_previous_decision_set_sha256=None,
            trusted_decision_set_sha256=trusted_current,
        )


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("source_variant_key", "variant:unseen", "unseen_source_variant_requires_review"),
        ("source_costbook_version", "insurance-2026-q3.v1", "unseen_source_version_requires_review"),
        ("source_artifact_sha256", "f" * 64, "stale_source_hash_requires_review"),
        ("controlled_unit", "job", "unseen_source_unit_requires_review"),
        ("work_action", "repair", "unseen_source_action_requires_review"),
    ],
)
def test_resolution_fails_closed_for_every_drift_dimension(
    field: str, value: str, reason: str
) -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    compiled = compile_scope_decisions_v2([record], [decision], as_of=AS_OF)
    request = {
        "source_variant_key": record.source_variant_key,
        "source_costbook_version": record.source_costbook_version,
        "source_artifact_sha256": record.source_artifact_sha256,
        "controlled_unit": record.controlled_unit,
        "work_action": record.work_action,
    }
    request[field] = value

    result = resolve_family_binding_v2(
        record,
        compiled,
        trusted_previous_decision_set_sha256=None,
        trusted_decision_set_sha256=_decision_set_sha256([decision]),
        **request,
    )

    assert result.eligible is False
    assert result.mapped_target_scope_id is None
    assert reason in result.reason_codes
    assert "Other" not in json.dumps(result.model_dump(mode="json"))


def test_unseen_family_and_stale_decision_bindings_fail_compilation() -> None:
    record = _queue()[0]
    valid_payload = _decision_payload(record)
    unseen = finalize_scope_decision(
        {**valid_payload, "decision_id": "unseen", "source_family_key": "family_999"}
    )
    with pytest.raises(ScopeGovernanceError, match="unseen source family"):
        compile_scope_decisions_v2([record], [unseen], as_of=AS_OF)

    for field, value in (
        ("source_variant_key", "variant:changed"),
        ("queue_record_sha256", "e" * 64),
        ("source_costbook_version", "insurance-2026-q3.v1"),
        ("source_artifact_sha256", "e" * 64),
        ("source_adapter_sha256", "e" * 64),
        ("target_catalog_version", "catalog.v3"),
        ("target_catalog_sha256", "e" * 64),
    ):
        stale = finalize_scope_decision(
            {**valid_payload, "decision_id": f"stale_{field}", field: value}
        )
        with pytest.raises(ScopeGovernanceError, match=field):
            compile_scope_decisions_v2([record], [stale], as_of=AS_OF)


def test_stale_binding_audit_counts_without_activating_or_discarding_history() -> None:
    record = _queue()[0]
    stale = finalize_scope_decision(
        {
            **_decision_payload(record),
            "queue_record_sha256": "e" * 64,
        }
    )

    findings = audit_scope_decision_bindings_v2([record], [stale])

    assert findings == {
        "decision_001": ("stale_queue_record_sha256_requires_review",)
    }
    with pytest.raises(ScopeGovernanceError, match="queue_record_sha256"):
        compile_scope_decisions_v2([record], [stale], as_of=AS_OF)


def test_decision_hash_target_compatibility_and_time_windows_fail_closed() -> None:
    record = _queue()[0]
    approved = finalize_scope_decision(_decision_payload(record))
    tampered = approved.model_copy(update={"rationale": "Tampered rationale after review."})
    with pytest.raises(ScopeGovernanceError, match="does not match"):
        compile_scope_decisions_v2([record], [tampered], as_of=AS_OF)

    with pytest.raises(ValidationError, match="approve requires exact"):
        finalize_scope_decision(
            _decision_payload(record, compatibility=_compatibility(exact=False))
        )
    outside = finalize_scope_decision(
        _decision_payload(record, target="roofing__shingle")
    )
    with pytest.raises(ScopeGovernanceError, match="outside exact governed candidates"):
        compile_scope_decisions_v2([record], [outside], as_of=AS_OF)
    expired = finalize_scope_decision(
        _decision_payload(record, effective_to=date(2026, 8, 23))
    )
    expired_compilation = compile_scope_decisions_v2(
        [record], [expired], as_of=AS_OF
    )
    assert expired_compilation.active_exact_mappings == {}
    assert expired_compilation.decisions[0].derived_status == "expired"
    assert expired_compilation.decisions[0].reason_codes == (
        "expired_decision_inactive",
    )
    future = finalize_scope_decision(
        _decision_payload(
            record,
            reviewed_at=datetime(2026, 8, 25, tzinfo=timezone.utc),
        )
    )
    future_compilation = compile_scope_decisions_v2(
        [record], [future], as_of=AS_OF
    )
    assert future_compilation.active_exact_mappings == {}
    assert future_compilation.decisions[0].derived_status == "future_reviewed"


@pytest.mark.parametrize(
    ("disposition", "relationship"),
    [
        (ScopeDisposition.COMPONENT_OF, "component_relationships"),
        (ScopeDisposition.ASSEMBLY_CANDIDATE, "assembly_candidates"),
    ],
)
def test_component_and_assembly_decisions_never_authorize_pooling(
    disposition: ScopeDisposition, relationship: str
) -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(
        _decision_payload(
            record,
            disposition=disposition,
            compatibility=_compatibility(exact=False),
        )
    )
    compiled = compile_scope_decisions_v2([record], [decision], as_of=AS_OF)

    assert compiled.active_exact_mappings == {}
    assert getattr(compiled, relationship) == {
        record.queue_record_sha256: "flooring__laminate"
    }
    assert compiled.decisions[0].cross_source_pooling_eligible is False


def test_create_new_scope_is_candidate_only_and_requires_namespace() -> None:
    record = _queue()[0]
    with pytest.raises(ValidationError, match="controlled: namespace"):
        finalize_scope_decision(
            _decision_payload(
                record,
                disposition=ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE,
                target="flooring__new",
            )
        )
    decision = finalize_scope_decision(
        _decision_payload(
            record,
            disposition=ScopeDisposition.CREATE_NEW_CONTROLLED_SCOPE,
            target="controlled:flooring_new",
            compatibility=_compatibility(exact=False),
        )
    )
    compiled = compile_scope_decisions_v2([record], [decision], as_of=AS_OF)
    assert compiled.active_exact_mappings == {}
    assert compiled.decisions[0].relationship_kind == "new_scope_candidate"
    assert compiled.decisions[0].cross_source_pooling_eligible is False


def test_conflict_requires_explicit_supersession_and_rollback_preserves_history() -> None:
    record = _queue()[0]
    first = finalize_scope_decision(_decision_payload(record))
    conflict = finalize_scope_decision(
        _decision_payload(record, decision_id="decision_002")
    )
    with pytest.raises(ScopeGovernanceError, match="lacks supersession"):
        compile_scope_decisions_v2([record], [first, conflict], as_of=AS_OF)

    replacement = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            disposition=ScopeDisposition.REJECT,
            target=None,
            compatibility=_compatibility(exact=False),
            reviewed_at=datetime(2026, 8, 24, 13, tzinfo=timezone.utc),
            supersedes="decision_001",
        )
    )
    rollback = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_003",
            reviewed_at=datetime(2026, 8, 24, 14, tzinfo=timezone.utc),
            supersedes="decision_002",
            rollback_of="decision_002",
        )
    )
    compiled = compile_scope_decisions_v2(
        [record], [rollback, first, replacement], as_of=AS_OF.replace(hour=15)
    )

    assert [item.decision_id for item in compiled.decisions] == [
        "decision_001",
        "decision_002",
        "decision_003",
    ]
    assert [item.derived_status for item in compiled.decisions] == [
        "superseded",
        "rolled_back",
        "active",
    ]
    assert compiled.active_exact_mappings == {
        record.queue_record_sha256: "flooring__laminate"
    }


def test_append_only_recompile_rejects_removed_history() -> None:
    record = _queue()[0]
    first = finalize_scope_decision(_decision_payload(record))
    prior = compile_scope_decisions_v2([record], [first], as_of=AS_OF)

    with pytest.raises(ScopeGovernanceError, match="removed or rewrote"):
        compile_scope_decisions_v2(
            [record],
            [],
            as_of=AS_OF,
            previous_decision_set_sha256=prior.decision_set_sha256,
            previous_decisions=(first,),
        )


def test_tracked_state_must_exactly_bind_private_append_only_ledger(
    tmp_path: Path,
) -> None:
    record = _queue()[0]
    first = finalize_scope_decision(_decision_payload(record))
    ledger = tmp_path / "decisions.jsonl"
    first_bytes = (first.model_dump_json() + "\n").encode("utf-8")
    ledger.write_bytes(first_bytes)
    state = {
        "input_artifacts": {
            "decision_ledger_sha256": hashlib.sha256(first_bytes).hexdigest(),
        },
        "decision_ledger": {
            "byte_count": len(first_bytes),
            "decision_count": 1,
            "decision_set_sha256": hashlib.sha256(
                first.decision_sha256.encode("utf-8")
            ).hexdigest(),
        },
    }

    assert validate_scope_state_ledger_binding_v2(
        state,
        ledger_path=ledger,
        trusted_decision_set_sha256=state["decision_ledger"][
            "decision_set_sha256"
        ],
    ) == (first,)

    second = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            disposition=ScopeDisposition.REJECT,
            target=None,
            compatibility=_compatibility(exact=False),
            reviewed_at=datetime(2026, 8, 24, 13, tzinfo=timezone.utc),
            supersedes="decision_001",
        )
    )
    ledger.write_bytes(
        first_bytes + (second.model_dump_json() + "\n").encode("utf-8")
    )
    with pytest.raises(
        ScopeGovernanceError,
        match="trusted current decision set",
    ):
        validate_scope_state_ledger_binding_v2(
            state,
            ledger_path=ledger,
            trusted_decision_set_sha256=state["decision_ledger"][
                "decision_set_sha256"
            ],
        )


def test_coherent_ledger_and_state_rewrite_requires_external_current_digest(
    tmp_path: Path,
) -> None:
    record = _queue()[0]
    first = finalize_scope_decision(_decision_payload(record))
    original_set_sha256 = hashlib.sha256(
        first.decision_sha256.encode("utf-8")
    ).hexdigest()
    ledger = tmp_path / "decisions.jsonl"
    ledger.write_text(first.model_dump_json() + "\n", encoding="utf-8")

    rewritten_payload = first.model_dump(mode="json")
    rewritten_payload["target_scope_id"] = "flooring__engineered_wood"
    _rehash_decision_payload(rewritten_payload)
    rewritten = finalize_scope_decision(
        {
            key: value
            for key, value in rewritten_payload.items()
            if key != "decision_sha256"
        }
    )
    rewritten_bytes = (rewritten.model_dump_json() + "\n").encode("utf-8")
    ledger.write_bytes(rewritten_bytes)
    rewritten_set_sha256 = hashlib.sha256(
        rewritten.decision_sha256.encode("utf-8")
    ).hexdigest()
    state = {
        "input_artifacts": {
            "decision_ledger_sha256": hashlib.sha256(
                rewritten_bytes
            ).hexdigest(),
        },
        "decision_ledger": {
            "byte_count": len(rewritten_bytes),
            "decision_count": 1,
            "decision_set_sha256": rewritten_set_sha256,
        },
    }

    with pytest.raises(ScopeGovernanceError, match="trusted current decision set"):
        load_scope_decision_ledger_v2(
            ledger,
            trusted_decision_set_sha256=original_set_sha256,
        )
    with pytest.raises(ScopeGovernanceError, match="trusted current decision set"):
        validate_scope_state_ledger_binding_v2(
            state,
            ledger_path=ledger,
            trusted_decision_set_sha256=original_set_sha256,
        )


def test_expired_history_can_be_retained_with_current_explicit_supersession() -> None:
    record = _queue()[0]
    expired = finalize_scope_decision(
        _decision_payload(
            record,
            effective_to=date(2026, 8, 20),
            reviewed_at=datetime(2026, 8, 19, tzinfo=timezone.utc),
        )
    )
    current = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            reviewed_at=datetime(2026, 8, 24, 11, tzinfo=timezone.utc),
            supersedes="decision_001",
        )
    )

    compiled = compile_scope_decisions_v2(
        [record], [expired, current], as_of=AS_OF
    )

    assert [item.decision_id for item in compiled.decisions] == [
        "decision_001",
        "decision_002",
    ]
    assert [item.derived_status for item in compiled.decisions] == [
        "superseded",
        "active",
    ]
    assert compiled.active_exact_mappings == {
        record.queue_record_sha256: "flooring__laminate"
    }


@pytest.mark.parametrize(
    ("reviewed_at", "effective_from", "successor_status"),
    [
        (
            datetime(2026, 8, 24, 11, tzinfo=timezone.utc),
            date(2026, 9, 1),
            "future_effective",
        ),
        (
            datetime(2026, 8, 25, tzinfo=timezone.utc),
            date(2026, 8, 19),
            "future_reviewed",
        ),
    ],
)
def test_future_successor_does_not_suppress_current_active_predecessor(
    reviewed_at: datetime,
    effective_from: date,
    successor_status: str,
) -> None:
    record = _queue()[0]
    current = finalize_scope_decision(
        _decision_payload(
            record,
            reviewed_at=datetime(2026, 8, 23, tzinfo=timezone.utc),
        )
    )
    future = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            reviewed_at=reviewed_at,
            effective_from=effective_from,
            supersedes="decision_001",
        )
    )

    compiled = compile_scope_decisions_v2(
        [record], [current, future], as_of=AS_OF
    )

    assert [item.derived_status for item in compiled.decisions] == [
        "active",
        successor_status,
    ]
    assert compiled.active_exact_mappings == {
        record.queue_record_sha256: "flooring__laminate"
    }
    assert compiled.active_exact_bindings[
        record.queue_record_sha256
    ].decision_id == "decision_001"


def test_non_overlapping_windows_do_not_require_supersession() -> None:
    record = _queue()[0]
    expired = finalize_scope_decision(
        _decision_payload(
            record,
            effective_to=date(2026, 8, 20),
            reviewed_at=datetime(2026, 8, 19, tzinfo=timezone.utc),
        )
    )
    current = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            reviewed_at=datetime(2026, 8, 21, tzinfo=timezone.utc),
            effective_from=date(2026, 8, 21),
        )
    )

    compiled = compile_scope_decisions_v2(
        [record], [expired, current], as_of=AS_OF
    )

    assert [item.derived_status for item in compiled.decisions] == [
        "expired",
        "active",
    ]
    assert compiled.active_exact_bindings[
        record.queue_record_sha256
    ].decision_id == "decision_002"


def test_commenced_expired_successor_does_not_resurrect_predecessor() -> None:
    record = _queue()[0]
    predecessor = finalize_scope_decision(
        _decision_payload(
            record,
            reviewed_at=datetime(2026, 8, 19, tzinfo=timezone.utc),
        )
    )
    short_successor = finalize_scope_decision(
        _decision_payload(
            record,
            decision_id="decision_002",
            disposition=ScopeDisposition.REJECT,
            target=None,
            compatibility=_compatibility(exact=False),
            reviewed_at=datetime(2026, 8, 20, tzinfo=timezone.utc),
            effective_from=date(2026, 8, 20),
            effective_to=date(2026, 8, 22),
            supersedes="decision_001",
        )
    )

    compiled = compile_scope_decisions_v2(
        [record], [predecessor, short_successor], as_of=AS_OF
    )

    assert [item.derived_status for item in compiled.decisions] == [
        "superseded",
        "expired",
    ]
    assert compiled.active_exact_mappings == {}


def test_duplicate_ids_and_cross_family_supersession_fail_closed() -> None:
    queue = _queue(_mapping_row("family_001"), _mapping_row("family_002"))
    first = finalize_scope_decision(_decision_payload(queue[0]))
    duplicate = finalize_scope_decision(_decision_payload(queue[1]))
    with pytest.raises(ScopeGovernanceError, match="unique and append-only"):
        compile_scope_decisions_v2(queue, [first, duplicate], as_of=AS_OF)
    cross_family = finalize_scope_decision(
        _decision_payload(
            queue[1], decision_id="decision_002", supersedes="decision_001"
        )
    )
    with pytest.raises(ScopeGovernanceError, match="missing or cross-family"):
        compile_scope_decisions_v2(queue, [first, cross_family], as_of=AS_OF)


def test_decision_set_change_invalidates_only_dependency_closure() -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    custom_graph = {
        "scope_decisions_v2": ["mapping", "report"],
        "mapping": ["canonical"],
        "canonical": ["evaluation", "model"],
        "evaluation": ["release"],
        "model": ["release"],
        "release": ["public_bundle"],
        "unrelated": ["never"],
    }
    graph = validate_scope_governance_contract()[
        "downstream_dependency_graph"
    ]
    changed = compile_scope_decisions_v2(
        [record],
        [decision],
        as_of=AS_OF,
        previous_decision_set_sha256=hashlib.sha256(b"").hexdigest(),
        previous_decisions=(),
    )
    unchanged = compile_scope_decisions_v2(
        [record],
        [decision],
        as_of=AS_OF,
        previous_decision_set_sha256=changed.decision_set_sha256,
        previous_decisions=(decision,),
    )

    assert changed.invalidated_downstream_artifacts == dependent_artifacts(
        ("scope_decisions_v2",), dependency_graph=graph
    )
    assert unchanged.invalidated_downstream_artifacts == ()
    assert dependent_artifacts(
        ("unrelated",), dependency_graph=custom_graph
    ) == ("never",)
    with pytest.raises(ScopeGovernanceError, match="governed dependency graph"):
        compile_scope_decisions_v2(
            [record],
            [decision],
            as_of=AS_OF,
            previous_decision_set_sha256=hashlib.sha256(b"").hexdigest(),
            previous_decisions=(),
            dependency_graph=custom_graph,
        )


@pytest.mark.parametrize(
    "invalidations",
    [(), ("fabricated_downstream_artifact",)],
)
def test_compilation_rederives_downstream_invalidations(
    invalidations: tuple[str, ...],
) -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    trusted_current = _decision_set_sha256([decision])
    changed = compile_scope_decisions_v2(
        [record],
        [decision],
        as_of=AS_OF,
        previous_decision_set_sha256=hashlib.sha256(b"").hexdigest(),
        previous_decisions=(),
    )
    assert changed.invalidated_downstream_artifacts
    payload = json.loads(scope_compilation_json_bytes(changed))
    payload["invalidated_downstream_artifacts"] = list(invalidations)
    _rehash_compilation_payload(payload)

    with pytest.raises(ValidationError, match="downstream invalidation"):
        ScopeDecisionCompilationV2.model_validate(
            payload,
            context={
                "trusted_previous_decision_set_sha256": (
                    changed.previous_decision_set_sha256
                ),
                "trusted_decision_set_sha256": trusted_current,
            },
        )


def test_compilation_rejects_coherent_invalidation_identity_rewrite() -> None:
    record = _queue()[0]
    decision = finalize_scope_decision(_decision_payload(record))
    trusted_current = _decision_set_sha256([decision])
    changed = compile_scope_decisions_v2(
        [record],
        [decision],
        as_of=AS_OF,
        previous_decision_set_sha256=hashlib.sha256(b"").hexdigest(),
        previous_decisions=(),
    )
    trusted_previous = changed.previous_decision_set_sha256
    payload = json.loads(scope_compilation_json_bytes(changed))
    rewritten_graph = {"scope_decisions_v2": []}
    payload["previous_decision_set_sha256"] = payload["decision_set_sha256"]
    payload["downstream_dependency_graph"] = rewritten_graph
    payload["dependency_graph_sha256"] = hashlib.sha256(
        json.dumps(
            rewritten_graph,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    payload["invalidated_downstream_artifacts"] = []
    _rehash_compilation_payload(payload)

    with pytest.raises(
        ValidationError,
        match="trusted prior decision set|governed dependency graph",
    ):
        ScopeDecisionCompilationV2.model_validate(
            payload,
            context={
                "trusted_previous_decision_set_sha256": trusted_previous,
                "trusted_decision_set_sha256": trusted_current,
            },
        )

    forged = changed.model_copy(
        update={
            "previous_decision_set_sha256": payload[
                "previous_decision_set_sha256"
            ],
            "downstream_dependency_graph": {"scope_decisions_v2": ()},
            "dependency_graph_sha256": payload["dependency_graph_sha256"],
            "invalidated_downstream_artifacts": (),
            "compilation_sha256": payload["compilation_sha256"],
        }
    )
    with pytest.raises(ScopeGovernanceError, match="compilation integrity"):
        resolve_family_binding_v2(
            record,
            forged,
            source_variant_key=record.source_variant_key,
            source_costbook_version=record.source_costbook_version,
            source_artifact_sha256=record.source_artifact_sha256,
            controlled_unit=record.controlled_unit,
            work_action=record.work_action,
            trusted_previous_decision_set_sha256=trusted_previous,
            trusted_decision_set_sha256=trusted_current,
        )


def test_quorum_counts_independent_identifiers_not_rows_or_components() -> None:
    policy = load_quorum_policy()
    base = {
        "source_family_id": "family_1",
        "property_id": "property_1",
        "project_id": "project_1",
        "market_id": "market_1",
        "relationship_kind": "exact_mapping",
        "independent_support_eligible": True,
    }
    frame = pd.DataFrame(
        [
            base,
            deepcopy(base),  # a duplicate row and repeated snapshot add no support
            {**base, "relationship_kind": "component_of", "source_family_id": "component"},
            {**base, "relationship_kind": "assembly_candidate", "source_family_id": "assembly"},
            {
                **base,
                "source_family_id": "ineligible",
                "independent_support_eligible": False,
            },
        ]
    )

    display = assess_evidence_quorum(frame, use="display_only", policy=policy)
    planning = assess_evidence_quorum(frame, use="planning_prior", policy=policy)

    assert display.independent_source_families == 1
    assert display.independent_properties == 1
    assert display.independent_projects == 1
    assert display.independent_markets == 1
    assert display.eligible_rows_after_relationship_exclusion == 2
    assert display.quorum_met is True
    assert display.automatic_approval is False
    assert planning.quorum_met is False
    assert planning.reason_codes == ("insufficient_independent_source_families",)


def test_component_relationship_spelling_cannot_satisfy_quorum() -> None:
    frame = pd.DataFrame(
        [
            {
                "source_family_id": f"family_{index}",
                "property_id": f"property_{index}",
                "project_id": f"project_{index}",
                "market_id": "market_1",
                "relationship_kind": "component_relationship",
                "independent_support_eligible": True,
            }
            for index in range(3)
        ]
    )

    result = assess_evidence_quorum(frame, use="planning_prior")

    assert result.independent_source_families == 0
    assert result.eligible_rows_after_relationship_exclusion == 0
    assert result.quorum_met is False


def test_quorum_rejects_unknown_use_or_missing_identity_columns() -> None:
    with pytest.raises(ScopeGovernanceError, match="unknown quorum use"):
        assess_evidence_quorum(pd.DataFrame(), use="unknown")
    with pytest.raises(ScopeGovernanceError, match="missing columns"):
        assess_evidence_quorum(pd.DataFrame({"source_family_id": []}), use="display_only")
