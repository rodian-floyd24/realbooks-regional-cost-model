"""CSV and visually verified PDF exports for property estimates."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from realbooks_cost_model.pricing.property_estimator import PropertyEstimate


def write_property_estimate_pdf(
    estimate: PropertyEstimate, output_path: str | Path | io.BytesIO
) -> Path | io.BytesIO:
    """Write a static underwriting/SOW report whose totals match the estimate."""

    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
        )
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("reportlab is required for PDF export") from exc

    destination: Path | io.BytesIO
    if isinstance(output_path, io.BytesIO):
        destination = output_path
        target: Any = destination
    else:
        destination = Path(output_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        target = str(destination)
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(
        target, pagesize=letter,
        rightMargin=0.45 * inch, leftMargin=0.45 * inch,
        topMargin=0.5 * inch, bottomMargin=0.5 * inch,
        title=f"RealBooks property estimate - {estimate.name}",
    )
    story: list[Any] = [
        Paragraph("RealBooks Property Rehabilitation Plan", styles["Title"]),
        Paragraph(estimate.name, styles["Heading2"]),
        Paragraph(
            f"Property: {estimate.property_id or 'not assigned'} | Project: "
            f"{estimate.project_id or 'not assigned'} | {estimate.state} "
            f"{estimate.property_zip or ''}", styles["BodyText"]
        ),
        Spacer(1, 10),
    ]
    summary = Table(
        [
            ["Planning allowance", "Before contingency", "Contingency", "Planning range"],
            [
                _money(estimate.final_planning_allowance),
                _money(estimate.total_before_contingency),
                _money(estimate.contingency_dollars),
                (
                    f"{_money(estimate.planning_low)} - {_money(estimate.planning_high)}"
                    if estimate.range_complete
                    and estimate.planning_low is not None
                    and estimate.planning_high is not None
                    else "Incomplete"
                ),
            ],
        ],
        colWidths=[1.8 * inch] * 4,
    )
    summary.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#17332d")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd8d3")),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    story.extend([summary, Spacer(1, 12), Paragraph("Category subtotals", styles["Heading2"])])
    category_data = [["Category", "Scope", "Contingency", "Final"]] + [
        [item.category, _money(item.before_contingency), _money(item.contingency), _money(item.final)]
        for item in estimate.category_subtotals
    ]
    category_table = Table(category_data, colWidths=[2.6 * inch, 1.45 * inch, 1.45 * inch, 1.45 * inch], repeatRows=1)
    category_table.setStyle(_table_style(colors))
    story.extend([category_table, Spacer(1, 12), Paragraph("Itemized scope", styles["Heading2"])])
    item_data = [["Category / scope", "Construction / job", "Qty", "Resolved", "Override", "Final + cont."]]
    for line in estimate.scope_lines:
        item_data.append(
            [
                Paragraph(f"<b>{line.category}</b><br/>{line.scope_name}", styles["BodyText"]),
                Paragraph(f"{_human(line.construction_subcategory or 'unconfirmed')}<br/>{_human(line.job_type or 'unspecified')}", styles["BodyText"]),
                f"{line.quantity:g} {line.unit}",
                _money(line.resolved_median_allowance),
                _money(line.manual_override_amount) if line.manual_override_amount is not None else "-",
                _money(line.effective_scope_allowance + line.contingency_amount),
            ]
        )
    item_table = Table(item_data, colWidths=[1.8 * inch, 1.5 * inch, 0.75 * inch, 1.05 * inch, 0.95 * inch, 1.15 * inch], repeatRows=1)
    item_table.setStyle(_table_style(colors))
    story.append(item_table)
    story.extend([PageBreak(), Paragraph("Important warnings", styles["Heading1"])])
    for warning in estimate.important_warnings or ["No additional warnings."]:
        story.append(Paragraph(f"- {warning}", styles["BodyText"]))
    story.extend(
        [
            Spacer(1, 10), Paragraph("Assumptions and notes", styles["Heading2"]),
            Paragraph(
                "Internal planning allowance only. The project range aggregates source dispersion; "
                "it is not a calibrated property-level predictive interval. Property square footage "
                "is diagnostic only. Overrides do not change source medians. Photos are documentation only.",
                styles["BodyText"],
            ),
            Spacer(1, 14), Paragraph("Evidence appendix", styles["Heading1"]),
        ]
    )
    evidence_data = [["Scope", "Fallback", "Role", "N", "P10 / median / P90", "Confidence"]]
    for line in estimate.scope_lines:
        evidence_data.append(
            [
                Paragraph(line.scope_name, styles["BodyText"]),
                Paragraph(_human(line.selected_hierarchy_level), styles["BodyText"]),
                Paragraph(_human(line.evidence.evidence_role.value), styles["BodyText"]),
                str(line.evidence.observation_count),
                f"{_number(line.evidence.p10_unit_cost)} / {_number(line.evidence.median_unit_cost)} / {_number(line.evidence.p90_unit_cost)}",
                f"{100 * line.evidence.mapping_confidence:.0f}%",
            ]
        )
    evidence_table = Table(evidence_data, colWidths=[1.55 * inch, 1.35 * inch, 1.15 * inch, 0.4 * inch, 1.55 * inch, 0.75 * inch], repeatRows=1)
    evidence_table.setStyle(_table_style(colors))
    story.extend(
        [
            evidence_table, Spacer(1, 12),
            Paragraph("Source composition", styles["Heading2"]),
            *[
                Paragraph(
                    f"<b>{line.scope_name}</b>: "
                    + ", ".join(
                        f"{role}={count}"
                        for role, count in sorted(line.evidence.source_composition.items())
                    ),
                    styles["BodyText"],
                )
                for line in estimate.scope_lines
            ],
            Spacer(1, 10),
            Paragraph("Photo documentation", styles["Heading2"]),
            *(
                [
                    Paragraph(
                        f"{photo.photo_id}: {photo.caption or 'no caption'}"
                        + (f" ({photo.room_or_system})" if photo.room_or_system else ""),
                        styles["BodyText"],
                    )
                    for photo in estimate.photos
                ]
                or [Paragraph("No photo references attached.", styles["BodyText"])]
            ),
            Spacer(1, 10),
            Paragraph(
                f"Calculated {estimate.updated_at.isoformat()} | schema {estimate.schema_version} | "
                f"calculation {estimate.calculation_version} | catalog {estimate.catalog_version} | "
                f"contingency {estimate.contingency_policy.policy_version}", styles["BodyText"]
            ),
        ]
    )
    doc.build(story, onFirstPage=_page_number, onLaterPages=_page_number)
    return destination


def property_estimate_pdf_bytes(estimate: PropertyEstimate) -> bytes:
    """Render only on explicit command and retain no shared or persistent file."""

    buffer = io.BytesIO()
    write_property_estimate_pdf(estimate, buffer)
    return buffer.getvalue()


def _money(value: float | None) -> str:
    return "-" if value is None else f"${value:,.2f}"


def _number(value: float | None) -> str:
    return "-" if value is None else f"{value:,.2f}"


def _human(value: str) -> str:
    return value.replace("__", " / ").replace("_", " ")


def _table_style(colors: Any) -> Any:
    from reportlab.platypus import TableStyle

    return TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8f1ed")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#aebdb7")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]
    )


def _page_number(canvas: Any, doc: Any) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(7.95 * 72, 0.28 * 72, f"Page {doc.page}")
    canvas.restoreState()
