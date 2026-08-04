from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from realbooks_cost_model.application.property_service import (
    AcceptedBidEvent,
    ActorContext,
    ApplicationRole,
    AuthorizationError,
    ContractorDocument,
    DocumentStatus,
    GovernedPropertyService,
    document_sha256,
)
from realbooks_cost_model.evaluation.property_operations import (
    BidMappingStatus,
    NormalizedBidLine,
    OperationalLearningStore,
    RecordOrigin,
)
from realbooks_cost_model.pricing.property_estimator import (
    PropertyEstimateInput,
    ScopeLineInput,
    calculate_property_estimate,
    estimate_input_fingerprint,
    property_version_contract,
)
from realbooks_cost_model.pricing.scope_catalog import load_scope_catalog


def actor(role: ApplicationRole | None, *, demo: bool = False) -> ActorContext:
    return ActorContext(actor_id="demo-user" if demo else "user-1", roles=frozenset(() if role is None else (role,)), authenticated_at=datetime(2026, 1, 1, tzinfo=timezone.utc), identity_provider="test", demo=demo)


def setup_estimate():
    catalog = load_scope_catalog()
    entry = next(iter(catalog.entries.values()))
    request = PropertyEstimateInput(property_id="property-1", project_id="project-1", property_zip="01234", scope_lines=[ScopeLineInput(line_id="line-1", scope_id=entry.scope_id, quantity=entry.basis_quantity, unit=entry.unit)])
    estimate = calculate_property_estimate(request, catalog=catalog, now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    fingerprint = estimate_input_fingerprint(request, catalog_version=catalog.version, as_of_year=2026)
    return estimate, fingerprint


def test_service_requires_roles_and_freshness(tmp_path) -> None:
    estimate, fingerprint = setup_estimate()
    service = GovernedPropertyService(OperationalLearningStore(tmp_path / "operations.sqlite"))
    with pytest.raises(AuthorizationError):
        service.capture_estimate(estimate, fingerprint, actor(None))
    stale = fingerprint.model_copy(update={"canonical_input_sha256": "0" * 64})
    with pytest.raises(Exception, match="stale"):
        service.capture_estimate(estimate, stale, actor(ApplicationRole.estimator))


def test_multiline_document_reconciliation_hash_and_acceptance(tmp_path) -> None:
    estimate, fingerprint = setup_estimate()
    service = GovernedPropertyService(OperationalLearningStore(tmp_path / "operations.sqlite"))
    estimate_record = service.capture_estimate(estimate, fingerprint, actor(ApplicationRole.estimator))
    digest, basis = document_sha256(file_bytes=b"synthetic contractor bid")
    lines = [
        NormalizedBidLine(original_description="Mapped work", amount=60, normalized_scope_id=estimate.scope_lines[0].scope_id, mapping_confidence=1, mapping_status=BidMappingStatus.mapped),
        NormalizedBidLine(original_description="Ambiguous allowance", amount=40, mapping_confidence=0, mapping_status=BidMappingStatus.ambiguous_lump_sum),
    ]
    document = ContractorDocument(
        operational_estimate_id=estimate_record.operational_estimate_id,
        contractor_identity_token="contractor-token",
        original_document_reference="private://bid-1",
        original_filename="synthetic.pdf",
        document_mime_type="application/pdf",
        original_document_sha256=digest,
        hash_basis=basis,
        received_date=date(2026, 1, 2),
        subtotal=100, document_total=100, lines=lines,
        actor_id="user-1", record_origin=RecordOrigin.prospective_live,
        version_contract=property_version_contract(estimate),
        canonical_input_sha256=fingerprint.canonical_input_sha256,
        created_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
    )
    service.create_document(estimate, fingerprint, actor(ApplicationRole.estimator), document)
    submitted = service.submit_document(estimate, fingerprint, actor(ApplicationRole.estimator), document)
    assert submitted.status == DocumentStatus.submitted
    assert submitted.lines[1].normalized_scope_id is None
    event = AcceptedBidEvent(
        operational_estimate_id=estimate_record.operational_estimate_id,
        document_id=document.document_id,
        actor_id="reviewer-1", accepted_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
        rationale="Reviewed and selected", canonical_input_sha256=fingerprint.canonical_input_sha256,
        version_contract=property_version_contract(estimate),
    )
    with pytest.raises(AuthorizationError):
        service.accept_bid(estimate, fingerprint, actor(ApplicationRole.estimator), event)
    service.accept_bid(estimate, fingerprint, actor(ApplicationRole.reviewer), event)
