#!/usr/bin/env python3
"""Generate or validate release-derived unified-pricing facts in operator docs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RELEASE = ROOT / "data/manifests/unified_pricing_release.v2.json"
DEFAULT_DOCUMENTS = (
    ROOT / "README.md",
    ROOT / "docs/CURRENT_STATE.md",
    ROOT / "docs/MODEL_CARD.md",
    ROOT / "docs/operations/UNIFIED_PRICING_RUNBOOK.md",
    ROOT / "docs/architecture/unified_pricing_estimator.md",
    ROOT / "docs/methodology/unified_pricing_evidence_and_estimator.md",
    ROOT
    / "docs/adr/0021-one-source-aware-pricing-table-and-governed-estimator.md",
)
DEFAULT_TRUST_ONLY_DOCUMENTS = (
    ROOT / "docs/architecture/unified_pricing_calculator_flow.mmd",
    ROOT / "docs/architecture/property_estimator.md",
    ROOT / "docs/calculator/priority_scope_project_calculator_v1.md",
    ROOT / "docs/calculator/priority_scope_project_calculator_v2.md",
)
ARCHITECTURE_DOCUMENT = ROOT / "docs/architecture/unified_pricing_estimator.md"
START = "<!-- BEGIN GENERATED UNIFIED PRICING RELEASE TRUTH -->"
END = "<!-- END GENERATED UNIFIED PRICING RELEASE TRUTH -->"


class DocumentationTruthError(ValueError):
    """Raised when release truth or a generated document block is invalid."""


def _release_payload(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DocumentationTruthError("release manifest is unreadable") from exc
    if not isinstance(payload, dict):
        raise DocumentationTruthError("release manifest root must be an object")
    return payload


def render_release_truth(payload: Mapping[str, Any]) -> str:
    """Render current facts directly from the trusted release manifest."""

    population = payload.get("population")
    architecture = payload.get("architecture")
    model = payload.get("model")
    policies = payload.get("head_serving_policies")
    governance = payload.get("governance_policy")
    source_governance = payload.get("source_governance")
    if not all(
        isinstance(value, Mapping)
        for value in (
            population,
            architecture,
            model,
            policies,
            governance,
            source_governance,
        )
    ):
        raise DocumentationTruthError("release lacks documentation truth sections")
    base = policies.get("base_unit_cost")
    scope = policies.get("scope_job_cost")
    promotion = architecture.get("production_promotion_summary")
    if not all(isinstance(value, Mapping) for value in (base, scope, promotion)):
        raise DocumentationTruthError("release lacks product-head truth")
    promoted = promotion.get("production_promoted_heads")
    if not isinstance(promoted, list):
        raise DocumentationTruthError("release promotion summary is malformed")
    excluded = int(population["evidence_record_count"]) - int(
        population["estimator_eligible_count"]
    )
    base_trust = (
        "Recommended allowance"
        if base.get("production_promotion") is not None
        else "Candidate estimate"
    )
    scope_trust = (
        "Recommended allowance"
        if scope.get("production_promotion") is not None
        else "Planning prior"
    )
    promoted_text = ", ".join(f"`{head}`" for head in promoted) or "none"
    source_counts = population.get("source_record_counts")
    evidence_counts = population.get("evidence_record_counts")
    insurance = source_governance.get("insurance_2026_q2")
    if not all(
        isinstance(value, Mapping)
        for value in (source_counts, evidence_counts, insurance)
    ):
        raise DocumentationTruthError("release lacks source documentation truth")
    approved_family_count = int(
        insurance["scope_mapping_rule_approved_family_count"]
    )
    approved_family_text = (
        "three" if approved_family_count == 3 else f"{approved_family_count:,}"
    )
    quarantined_family_count = int(
        insurance["scope_mapping_quarantined_family_count"]
    )
    return "\n".join(
        [
            START,
            "## Unified pricing release truth (generated)",
            "",
            f"- Release: `{payload['release_version']}` (effective `{payload['effective_at']}`).",
            (
                f"- Governance policy: `{governance['version']}`; current release "
                "facts remain authoritative in the hash-bound release manifest."
            ),
            (
                f"- Model: `{model['model_version']}`; canonical evidence contract "
                f"`{model['canonical_evidence_contract_version']}`; evaluation "
                f"`{payload['evaluation_version']}`."
            ),
            (
                "- Private-local required assets: model "
                f"`{architecture['streamlit_default_model_path']}` via "
                f"`{architecture['streamlit_model_path_environment_variable']}`; "
                "evidence "
                f"`{architecture['streamlit_default_evidence_path']}` via "
                f"`{architecture['streamlit_evidence_path_environment_variable']}`; "
                "dispositions "
                f"`{architecture['streamlit_default_dispositions_path']}` via "
                f"`{architecture['streamlit_dispositions_path_environment_variable']}`; "
                "evaluation "
                f"`{architecture['streamlit_default_evaluation_path']}` via "
                f"`{architecture['streamlit_evaluation_path_environment_variable']}`; "
                "release "
                f"`{architecture['streamlit_default_release_path']}` via "
                f"`{architecture['streamlit_release_path_environment_variable']}` "
                "with digest "
                f"`{architecture['streamlit_release_sha256_environment_variable']}`; "
                "state multipliers "
                f"`{architecture['streamlit_default_state_multipliers_path']}` via "
                f"`{architecture['streamlit_state_multipliers_path_environment_variable']}`; "
                f"governance policy `{governance['path']}`."
            ),
            (
                f"- Population: {int(population['source_record_count']):,} source "
                f"records, {int(population['evidence_record_count']):,} target-aware "
                f"evidence records, {int(population['estimator_eligible_count']):,} "
                f"estimator-admitted, and {excluded:,} excluded."
            ),
            (
                "- Source populations (source/evidence): "
                f"Insurance {int(source_counts['insurance_2026_q2']):,}/"
                f"{int(evidence_counts['insurance_2026_q2']):,}; Faster Freedom "
                f"{int(source_counts['faster_freedom']):,}/"
                f"{int(evidence_counts['faster_freedom']):,}; K5 "
                f"{int(source_counts['k5']):,}/{int(evidence_counts['k5']):,}; "
                f"RealBooks {int(source_counts['realbooks']):,}/"
                f"{int(evidence_counts['realbooks']):,}."
            ),
            (
                "- Insurance mapping status: All Insurance families were "
                "deterministically reconciled and governed; "
                f"{approved_family_text} are currently approved for pricing and "
                f"the remaining {quarantined_family_count:,} are safely "
                "quarantined pending review. Current review evidence records "
                f"{int(insurance['scope_mapping_human_reviewed_decision_family_count']):,} "
                "human-reviewed decisions; "
                f"{int(insurance['scope_mapping_human_reviewed_approved_family_count']):,} "
                "human-reviewed approvals."
            ),
            (
                f"- Calculator: `{architecture['streamlit_calculator_version']}`; "
                f"allowance calculation `{architecture['streamlit_allowance_calculation_version']}`; "
                f"contingency `{architecture['streamlit_contingency_rate']}`; "
                f"default trust mode `{architecture['streamlit_default_serving_mode']}`."
            ),
            (
                "- Public lookup disclosure: "
                f"`{architecture['public_lookup_disclosure_policy_version']}`; "
                f"minimum {int(architecture['public_lookup_minimum_row_count'])} rows "
                f"and {int(architecture['public_lookup_minimum_family_count'])} "
                "independent families; singleton cells "
                f"`{'allowed' if architecture['public_lookup_singleton_cells_allowed'] else 'forbidden'}`; "
                "published levels "
                f"`{','.join(architecture['public_lookup_published_levels'])}`; "
                "complementary suppression "
                f"`{architecture['public_lookup_complementary_suppression_policy']}`."
            ),
            (
                "- Public choice disclosure: "
                f"`{architecture['public_choice_disclosure_policy_version']}`; "
                f"minimum {int(architecture['public_choice_minimum_row_count'])} rows "
                f"and {int(architecture['public_choice_minimum_family_count'])} "
                "independent families on the exact sanitized projection; singleton "
                "projections "
                f"`{'allowed' if architecture['public_choice_singleton_projections_allowed'] else 'forbidden'}`; "
                f"descriptions `{architecture['public_choice_description_policy']}`; "
                f"identifiers `{architecture['public_choice_identifier_policy']}`."
            ),
            (
                "- Public value coarsening: "
                f"`{architecture['public_lookup_value_policy_version']}`; monetary "
                f"bucket `{architecture['public_lookup_monetary_bucket_width']}`; "
                "labor-productivity bucket "
                f"`{architecture['public_lookup_productivity_bucket_width']}`; "
                "private-target reproduction "
                f"`{'allowed' if architecture['public_lookup_private_target_value_reproduction_allowed'] else 'forbidden'}`."
            ),
            (
                f"- `base_unit_cost`: class `{base['classification']}`, evaluation "
                f"`{base['evaluation_decision']}`, production promotion "
                f"`{'present' if base.get('production_promotion') is not None else 'absent'}`; "
                f"internal-research label `{base_trust}`."
            ),
            (
                f"- `scope_job_cost`: class `{scope['classification']}`, evaluation "
                f"`{scope['evaluation_decision']}`, production promotion "
                f"`{'present' if scope.get('production_promotion') is not None else 'absent'}`; "
                f"internal-research label `{scope_trust}`."
            ),
            f"- Production-promoted heads: {promoted_text}.",
            (
                "- Governed recommendation mode fails closed for the current product "
                "heads; it returns no recommended monetary result without a valid "
                "reviewer-approved, versioned, hash-bound promotion record."
            ),
            END,
        ]
    )


def replace_release_truth(document: str, block: str) -> str:
    """Replace one generated block, or insert it after the document title."""

    start_count = document.count(START)
    end_count = document.count(END)
    if start_count != end_count or start_count > 1:
        raise DocumentationTruthError("document has malformed release-truth markers")
    if start_count == 1:
        prefix, remainder = document.split(START, 1)
        _, suffix = remainder.split(END, 1)
        return prefix.rstrip() + "\n\n" + block + suffix
    first_line, separator, remainder = document.partition("\n")
    if not separator or not first_line.startswith("# "):
        raise DocumentationTruthError("document lacks a top-level title")
    return first_line + "\n\n" + block + "\n\n" + remainder.lstrip("\n")


def validate_document(path: Path, expected_block: str) -> None:
    """Require exactly the release-derived block for one document."""

    try:
        document = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DocumentationTruthError(f"required document is missing: {path.name}") from exc
    if document.count(START) != 1 or document.count(END) != 1:
        raise DocumentationTruthError(f"{path.name} lacks one generated truth block")
    actual = START + document.split(START, 1)[1].split(END, 1)[0] + END
    if actual != expected_block:
        raise DocumentationTruthError(f"{path.name} contradicts current release truth")


def validate_unmarked_head_claims(
    path: Path,
    payload: Mapping[str, Any],
) -> None:
    """Keep every governed head promotion claim inside the generated block."""

    document = path.read_text(encoding="utf-8")
    before, remainder = document.split(START, 1)
    _, after = remainder.split(END, 1)
    prose = before + "\n" + after
    policies = payload.get("head_serving_policies")
    if not isinstance(policies, Mapping):
        raise DocumentationTruthError("release lacks product-head truth")
    promotion_words = (
        r"(?:production(?:-|\s+)?promot\w*|promot\w*|approv\w*|live|"
        r"recommend\w*|validat\w*|final|observ\w*|authoritative)"
    )
    for raw_head, raw_policy in policies.items():
        if not isinstance(raw_policy, Mapping):
            raise DocumentationTruthError("release head policy is malformed")
        aliases = {
            str(raw_head),
            str(raw_head).replace("_", " "),
            str(raw_head).replace("_", "-"),
        }
        alias_pattern = "(?:" + "|".join(
            re.escape(alias) for alias in sorted(aliases)
        ) + ")"
        claim_patterns = (
            rf"\b{alias_pattern}\b.{{0,100}}\b{promotion_words}\b",
            rf"\b{promotion_words}\b.{{0,100}}\b{alias_pattern}\b",
        )
        if any(
            re.search(pattern, prose, flags=re.IGNORECASE | re.DOTALL)
            for pattern in claim_patterns
        ):
            raise DocumentationTruthError(
                f"{path.name} has controlled head prose outside the generated block"
            )
    controlled_patterns = (
        r"\b\d[\d,]*\s+(?:target-aware\s+)?(?:source|evidence)\s+(?:records|rows)\b",
        r"\b\d[\d,]*\s+(?:are\s+)?estimator-admitted\b",
        r"\b\d[\d,]*\s+RealBooks\s+(?:records|rows|items)\b",
        r"\b\d[\d,]*-item/\d[\d,]*-calculation count gate\b",
        r"\bcurrent active linked cohort\s+(?:is|of)\s+\d[\d,]*/\d[\d,]*\b",
        r"\bRealBooks reconciliation.{0,60}\b\d[\d,]*\b",
        r"\b(?:zero|\d[\d,]*)\s+rows?\s+pass\b",
        r"\bRealBooks.{0,100}\b(?:zero|no)\s+(?:estimator-)?(?:admitted|eligible)\b",
        (
            r"^\|\s*(?:Insurance 2026 Q2|Faster Freedom|K5|RealBooks)\s*\|"
            r"\s*\d[\d,]*\s*\|\s*\d[\d,]*\s*\|"
        ),
        (
            r"\b(?:the|all|every|current)\s+(?:(?:product|pricing)\s+)*heads?"
            r".{0,80}\b(?:production|promot\w*|approv\w*|live|recommend\w*|"
            r"validat\w*|final|observ\w*|authoritative)\b"
        ),
        (
            r"\b(?:production|promot\w*|approv\w*|live|recommend\w*|validat\w*|"
            r"final|observ\w*|authoritative)\b.{0,80}"
            r"\b(?:the|all|every|current)\s+(?:(?:product|pricing)\s+)*heads?\b"
        ),
    )
    if any(
        re.search(pattern, prose, flags=re.IGNORECASE | re.DOTALL | re.MULTILINE)
        for pattern in controlled_patterns
    ):
        raise DocumentationTruthError(
            f"{path.name} has controlled release facts outside the generated block"
        )
    validate_controlled_versions(path, payload)


def validate_controlled_versions(
    path: Path,
    payload: Mapping[str, Any],
) -> None:
    """Reject stale calculator/model/release versions in any active document."""

    try:
        document = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DocumentationTruthError(
            f"required version-controlled document is missing: {path.name}"
        ) from exc
    if START in document and END in document:
        before, remainder = document.split(START, 1)
        _, after = remainder.split(END, 1)
        prose = before + "\n" + after
    else:
        prose = document
    architecture = payload.get("architecture")
    model = payload.get("model")
    if not isinstance(architecture, Mapping):
        raise DocumentationTruthError("release lacks calculator truth")
    if not isinstance(model, Mapping):
        raise DocumentationTruthError("release lacks model truth")
    allowed_versions = {
        str(payload.get("release_version")),
        str(model.get("model_version")),
        str(architecture.get("streamlit_calculator_version")),
        str(architecture.get("streamlit_allowance_calculation_version")),
    }
    version_pattern = re.compile(
        r"\b(?:unified-pricing-(?:release|calculator|allowance)|"
        r"unified-source-aware-pricing-hierarchy)\.[A-Za-z0-9_.-]+\b",
        flags=re.IGNORECASE,
    )
    if any(
        match.group(0) not in allowed_versions
        for match in version_pattern.finditer(prose)
    ):
        raise DocumentationTruthError(
            f"{path.name} has a stale controlled version outside the generated block"
        )
    calculator_version = str(architecture.get("streamlit_calculator_version"))
    calculator_suffix = calculator_version.rsplit(".", maxsplit=1)[-1]
    shorthand_pattern = re.compile(
        r"(?<!project\s)\b(?:unified\s+Streamlit\s+)?calculator\s+"
        r"(v[0-9]+(?:\.[0-9]+)*)\b",
        flags=re.IGNORECASE,
    )
    if any(
        match.group(1).casefold() != calculator_suffix.casefold()
        for match in shorthand_pattern.finditer(prose)
    ):
        raise DocumentationTruthError(
            f"{path.name} has a stale controlled version outside the generated block"
        )


def validate_supported_trust_phrasing(path: Path) -> None:
    """Reject product-result wording outside the centralized exact labels."""

    try:
        document = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DocumentationTruthError(
            f"required trust-label document is missing: {path.name}"
        ) from exc
    if START in document and END in document:
        before, remainder = document.split(START, 1)
        _, after = remainder.split(END, 1)
        document = before + "\n" + after
    document = re.sub(r"```.*?```", "", document, flags=re.DOTALL)
    document = re.sub(r"`[^`\n]+`", "", document)
    # Markdown commonly wraps one prose sentence across physical lines. Treat
    # those soft wraps as spaces while retaining tables, headings, list items,
    # and blank-line paragraph bounds as independent clauses.
    document = re.sub(r"\r\n?", "\n", document)
    document = re.sub(
        r"(?m)^\s*\|.*$",
        lambda match: "\n\n" + match.group(0) + "\n\n",
        document,
    )
    document = re.sub(
        r"(?m)^(?=\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s))",
        "\n\n",
        document,
    )
    document = re.sub(r"(?<!\n)\n(?!\n)", " ", document)
    contraction_expansions = {
        r"\bisn['’]t\b": "is not",
        r"\baren['’]t\b": "are not",
        r"\bwasn['’]t\b": "was not",
        r"\bweren['’]t\b": "were not",
        r"\bdoesn['’]t\b": "does not",
        r"\bdon['’]t\b": "do not",
        r"\bdidn['’]t\b": "did not",
        r"\bcan['’]t\b": "can not",
        r"\bcannot\b": "can not",
        r"\bcouldn['’]t\b": "could not",
        r"\bshouldn['’]t\b": "should not",
        r"\bwouldn['’]t\b": "would not",
        r"\bwon['’]t\b": "will not",
        r"\bhasn['’]t\b": "has not",
        r"\bhaven['’]t\b": "have not",
        r"\bhadn['’]t\b": "had not",
    }
    for contracted, expanded in contraction_expansions.items():
        document = re.sub(contracted, expanded, document, flags=re.IGNORECASE)
    trust = (
        r"(?:final|validated|promoted|authoritative|"
        r"recommend(?:s|ed|ing)?|observed)"
    )
    result = r"(?:allowance|estimate|price|pricing|result)s?"
    result_subject = r"(?:allowance|cost|estimate|price|pricing|result)s?"
    trust_word = re.compile(rf"\b{trust}\b", flags=re.IGNORECASE)
    result_word = re.compile(rf"\b{result_subject}\b", flags=re.IGNORECASE)
    trust_before_result = re.compile(
        rf"\b{trust}\b[^,:.!?]{{0,120}}\b{result}\b",
        flags=re.IGNORECASE,
    )
    trust_prefixed_result = re.compile(
        rf"\b{trust}\b\s*(?::|—|–|\s--\s)\s*"
        rf"(?:this|that|the|these|those)?\s*\b{result_subject}\b",
        flags=re.IGNORECASE,
    )
    result_copular_trust = re.compile(
        rf"\b{result_subject}\b[^;:.!?]{{0,100}}"
        rf"\b(?:is|are|was|were|be|became|becomes?|becoming|"
        rf"remains?|remained|remaining|has\s+been|have\s+been|"
        rf"had\s+been|has\b[^;:.!?]{{0,60}}\bbecome|"
        rf"have\b[^;:.!?]{{0,60}}\bbecome|"
        rf"had\b[^;:.!?]{{0,60}}\bbecome)\b"
        rf"[^;:.!?]{{0,100}}\b{trust}\b",
        flags=re.IGNORECASE,
    )
    result_predicate_trust = re.compile(
        rf"\b{result_subject}\b[^;:.!?]{{0,100}}"
        rf"\b(?:represent|represents|represented|representing|"
        rf"constitute|constitutes|constituted|constituting|"
        rf"reflect|reflects|reflected|reflecting|"
        rf"come|comes|came|coming|"
        rf"derive|derives|derived|deriving|"
        rf"qualify|qualifies|qualified|qualifying|"
        rf"match|matches|matched|matching|"
        rf"reproduce|reproduces|reproduced|reproducing)\b"
        rf"[^;:.!?]{{0,100}}\b{trust}\b",
        flags=re.IGNORECASE,
    )
    pronoun_linked_trust = re.compile(
        rf"(?:[:,;()—–]|\s--\s|\b(?:but|and|while|although|though|yet|"
        rf"however|whereas|because|nevertheless|nonetheless)\b)\s*"
        rf"\b(?:it|they|this|that|these|those)\b"
        rf"[^:.!?]{{0,40}}\b(?:is|are|was|were|be|became|becomes?|"
        rf"becoming|remains?|remained|remaining|"
        rf"has\s+been|have\s+been|had\s+been)\b"
        rf"[^:.!?]{{0,80}}\b{trust}\b",
        flags=re.IGNORECASE,
    )
    meta_subject = re.compile(
        r"\b(?:checker|check|gate|test|rule|linter|validator|regex|pattern)\b",
        flags=re.IGNORECASE,
    )
    meta_action = re.compile(
        r"\b(?:catches?|detects?|rejects?|flags?|forbids?|blocks?|scans?|"
        r"recognizes?|allows?|permits?|asserts?|tests?)\b",
        flags=re.IGNORECASE,
    )
    negation_modifier = (
        r"(?:yet|currently|presently|now|actually|necessarily|fully|"
        r"independently|sufficiently|truly|properly|formally|officially)"
    )
    directly_negated = re.compile(
        rf"(?:"
        rf"\b(?:not|never)\s+(?:(?:{negation_modifier})\s+){{0,3}}"
        rf"\b{trust}\b"
        rf"|\b(?:not|never)\s+(?:considered|deemed|classified|presented|"
        rf"represented|treated|regarded|labeled|labelled|relabeled|relabelled)"
        rf"(?:\s+as)?\s+"
        rf"(?:(?:{negation_modifier})\s+){{0,3}}\b{trust}\b"
        rf"|\b{result}\b\s+(?:is|are|was|were|be|become)\s+"
        rf"(?:not|never)\s+(?:an?\s+)?(?:(?:{negation_modifier})\s+){{0,3}}"
        rf"\b{trust}\b"
        rf"|\b{result}\b[^;:.!?]{{0,40}}"
        rf"\b(?:is|are|was|were|be|been)\s+(?:not|never)\s+"
        rf"(?:scored|considered|deemed|classified|presented|represented|"
        rf"treated|regarded|based|grounded|derived)"
        rf"(?:\s+(?:as|on|in|from))?\b[^;:.!?]{{0,40}}\b{trust}\b"
        rf"|\b(?:no|without|not)\s+(?:an?\s+|the\s+)?"
        rf"(?:(?:{negation_modifier})\s+){{0,3}}"
        rf"\b{trust}\b[^,;:.!?]{{0,80}}\b{result}\b"
        rf"|\bno\b[^,;:.!?]{{0,80}}\b{result}\b"
        rf"[^,;:.!?]{{0,80}}\b(?:is|are|was|were|be)\b"
        rf"[^,;:.!?]{{0,40}}\b{trust}\b"
        rf"|\b(?:does|do|did|will|would|can|could|should|may|might|must)\s+"
        rf"(?:not|never)\s+"
        rf"(?:return|produce|provide|represent|constitute|claim|establish|"
        rf"support|render|make|recommend|qualify(?:\s+as)?)\b"
        rf"[^;:.!?]{{0,100}}"
        rf"(?:\b{trust}\b[^;:.!?]{{0,80}}\b{result}\b"
        rf"|\b{result}\b[^;:.!?]{{0,80}}\b{trust}\b)"
        rf"|\b{result}\b[^;:.!?]{{0,60}}"
        rf"\b(?:does|do|did|will|would|can|could|should|may|might|must)\s+"
        rf"(?:not|never)\s+"
        rf"(?:represent|constitute|establish|support|claim|remain|become|"
        rf"reflect|match|reproduce)\w*\b"
        rf"[^;:.!?]{{0,80}}\b{trust}\b"
        rf"|\bneither\b[^;:.!?]{{0,100}}\b{trust}\b"
        rf"[^;:.!?]{{0,50}}\bnor\b[^;:.!?]{{0,50}}\b{trust}\b"
        rf"|\bneither\b[^;:.!?]{{0,100}}\b{result}\b"
        rf"[^;:.!?]{{0,50}}\bnor\b[^;:.!?]{{0,50}}\b{result}\b"
        rf"[^;:.!?]{{0,100}}\b{trust}\b"
        rf"|\bnot\b\s+(?:(?:{negation_modifier})\s+){{0,3}}"
        rf"\b{trust}\b\s+(?:or|nor)\s+"
        rf"(?:(?:{negation_modifier})\s+){{0,3}}\b{trust}\b"
        rf"|\bnot\b[^;:.!?]{{0,80}}\bnever\b[^;:.!?]{{0,80}}"
        rf"\b{trust}\b"
        rf")",
        flags=re.IGNORECASE,
    )
    coordinated_negation = re.compile(
        rf"\bnot\b\s+(?:(?:{negation_modifier})\s+){{0,3}}"
        rf"\b{trust}\b\s+(?:or|nor)\s+"
        rf"(?:(?:{negation_modifier})\s+){{0,3}}\b{trust}\b",
        flags=re.IGNORECASE,
    )
    for clause in re.split(r"[.!?]+|\n{2,}", document):
        trust_matches = tuple(trust_word.finditer(clause))
        if not trust_matches or not result_word.search(clause):
            continue
        positive_matches = tuple(
            match
            for pattern in (
                trust_before_result,
                trust_prefixed_result,
                result_copular_trust,
                result_predicate_trust,
                pronoun_linked_trust,
            )
            for match in pattern.finditer(clause)
        )
        if not positive_matches:
            continue
        negated_matches = (
            *directly_negated.finditer(clause),
            *coordinated_negation.finditer(clause),
        )
        assertion_boundaries = tuple(
            re.finditer(
                r"[,;:()—–]|\s--\s|\b(?:but|and|while|although|though|yet|"
                r"however|whereas|because|nevertheless|nonetheless)\b",
                clause,
                flags=re.IGNORECASE,
            )
        )

        def is_meta_exempt(trust_match: re.Match[str]) -> bool:
            assertion_start = max(
                (
                    boundary.end()
                    for boundary in assertion_boundaries
                    if boundary.end() <= trust_match.start()
                ),
                default=0,
            )
            assertion_end = min(
                (
                    boundary.start()
                    for boundary in assertion_boundaries
                    if boundary.start() >= trust_match.end()
                ),
                default=len(clause),
            )
            assertion = clause[assertion_start:assertion_end]
            return bool(
                meta_subject.search(assertion) and meta_action.search(assertion)
            )

        unsupported_trust_claim = any(
            any(
                positive.start() <= trust_match.start()
                and trust_match.end() <= positive.end()
                for positive in positive_matches
            )
            and not any(
                negated.start() <= trust_match.start()
                and trust_match.end() <= negated.end()
                for negated in negated_matches
            )
            and not is_meta_exempt(trust_match)
            for trust_match in trust_matches
        )
        if not unsupported_trust_claim:
            continue
        excerpt = " ".join(clause.split())[:160]
        raise DocumentationTruthError(
            f"{path.name} has an unsupported pricing trust phrase: {excerpt}"
        )


def validate_architecture_document(
    path: Path,
    payload: Mapping[str, Any],
) -> None:
    """Cross-check the hand-maintained architecture's mutable release facts."""

    architecture = payload.get("architecture")
    if not isinstance(architecture, Mapping):
        raise DocumentationTruthError("release lacks architecture truth")
    try:
        document = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DocumentationTruthError("architecture document is missing") from exc
    expected_block = render_release_truth(payload)
    validate_document(path, expected_block)
    validate_unmarked_head_claims(path, payload)
    required = {
        "data/manifests/unified_pricing_release.v2.json",
        "A public lookup value is never equal to any admitted private target value",
    }
    normalized_document = " ".join(document.split())
    if any(
        item not in document and " ".join(item.split()) not in normalized_document
        for item in required
    ):
        raise DocumentationTruthError(
            "unified pricing architecture contradicts current release truth"
        )
    if "53,079" in document or "unified_pricing_release.v1.json" in document:
        raise DocumentationTruthError(
            "unified pricing architecture contains stale release facts"
        )
    manual_prose = document.split(END, maxsplit=1)[-1]
    required_private_assets = {
        str(architecture[field])
        for field in (
            "streamlit_default_model_path",
            "streamlit_default_evidence_path",
            "streamlit_default_dispositions_path",
            "streamlit_default_evaluation_path",
            "streamlit_default_release_path",
            "streamlit_default_state_multipliers_path",
            "streamlit_model_path_environment_variable",
            "streamlit_evidence_path_environment_variable",
            "streamlit_dispositions_path_environment_variable",
            "streamlit_evaluation_path_environment_variable",
            "streamlit_release_path_environment_variable",
            "streamlit_release_sha256_environment_variable",
            "streamlit_state_multipliers_path_environment_variable",
        )
    }
    if any(item not in manual_prose for item in required_private_assets):
        raise DocumentationTruthError(
            "unified pricing architecture omits a required private-local asset fact"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, default=DEFAULT_RELEASE)
    parser.add_argument("--architecture", type=Path, default=ARCHITECTURE_DOCUMENT)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("documents", nargs="*", type=Path)
    args = parser.parse_args(argv)
    documents = args.documents or list(DEFAULT_DOCUMENTS)
    payload = _release_payload(args.release)
    block = render_release_truth(payload)
    try:
        if args.write:
            for path in documents:
                document = path.read_text(encoding="utf-8")
                path.write_text(
                    replace_release_truth(document, block),
                    encoding="utf-8",
                )
                print(f"updated {path}")
        else:
            for path in documents:
                validate_document(path, block)
                validate_unmarked_head_claims(path, payload)
                validate_supported_trust_phrasing(path)
            if not args.documents:
                for path in DEFAULT_TRUST_ONLY_DOCUMENTS:
                    validate_supported_trust_phrasing(path)
                    validate_controlled_versions(path, payload)
            validate_architecture_document(args.architecture, payload)
            print(f"Validated release truth in {len(documents)} documents")
        return 0
    except (OSError, DocumentationTruthError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
