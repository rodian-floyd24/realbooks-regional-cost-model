#!/usr/bin/env python3
"""Render the plain-language model maintenance guides as polished PDFs."""

from __future__ import annotations

import argparse
from html import escape
from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output/pdf"
GUIDES = {
    ROOT / "docs/guides/ADDING_CATEGORIES.md": (
        OUTPUT_DIR / "realbooks_adding_categories_guide.pdf"
    ),
    ROOT / "docs/guides/MODEL_TUNING_AND_WEIGHTS.md": (
        OUTPUT_DIR / "realbooks_model_tuning_and_weights_guide.pdf"
    ),
}

NAVY = colors.HexColor("#17324D")
TEAL = colors.HexColor("#1F7A8C")
PALE_TEAL = colors.HexColor("#EAF4F5")
PALE_GOLD = colors.HexColor("#FFF5DC")
GOLD = colors.HexColor("#D9A441")
INK = colors.HexColor("#24323D")
MUTED = colors.HexColor("#5C6B73")
LINE = colors.HexColor("#CFD8DC")


def _inline(text: str) -> str:
    """Escape text and apply the small inline subset used by the guides."""

    value = escape(text)
    value = re.sub(r"`([^`]+)`", r'<font name="Courier">\1</font>', value)
    value = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", value)
    return value


def _styles() -> dict[str, ParagraphStyle]:
    sample = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "GuideTitle",
            parent=sample["Title"],
            fontName="Helvetica-Bold",
            fontSize=25,
            leading=29,
            textColor=NAVY,
            alignment=TA_LEFT,
            spaceAfter=11,
        ),
        "subtitle": ParagraphStyle(
            "GuideSubtitle",
            parent=sample["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=TEAL,
            spaceBefore=0,
            spaceAfter=16,
        ),
        "h2": ParagraphStyle(
            "GuideH2",
            parent=sample["Heading2"],
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=NAVY,
            spaceBefore=13,
            spaceAfter=7,
            keepWithNext=True,
        ),
        "h3": ParagraphStyle(
            "GuideH3",
            parent=sample["Heading3"],
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=TEAL,
            spaceBefore=9,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "GuideBody",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=9.6,
            leading=13.7,
            textColor=INK,
            spaceAfter=6,
        ),
        "bullet": ParagraphStyle(
            "GuideBullet",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=9.4,
            leading=13,
            textColor=INK,
            leftIndent=2,
        ),
        "table_header": ParagraphStyle(
            "GuideTableHeader",
            parent=sample["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=7.8,
            leading=9.8,
            textColor=colors.white,
            alignment=TA_CENTER,
        ),
        "table_cell": ParagraphStyle(
            "GuideTableCell",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=7.7,
            leading=9.8,
            textColor=INK,
        ),
        "callout": ParagraphStyle(
            "GuideCallout",
            parent=sample["BodyText"],
            fontName="Helvetica-Bold",
            fontSize=9.3,
            leading=13,
            textColor=NAVY,
        ),
        "code": ParagraphStyle(
            "GuideCode",
            parent=sample["Code"],
            fontName="Courier",
            fontSize=8.2,
            leading=11,
            textColor=INK,
            leftIndent=8,
        ),
        "small": ParagraphStyle(
            "GuideSmall",
            parent=sample["BodyText"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=9.5,
            textColor=MUTED,
        ),
    }


def _table(rows: list[list[str]], styles: dict[str, ParagraphStyle], width: float) -> Table:
    columns = len(rows[0])
    rendered: list[list[Paragraph]] = []
    for row_index, row in enumerate(rows):
        style = styles["table_header"] if row_index == 0 else styles["table_cell"]
        rendered.append([Paragraph(_inline(cell), style) for cell in row])
    table = Table(rendered, colWidths=[width / columns] * columns, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.45, LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE_TEAL]),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _list(items: list[str], ordered: bool, styles: dict[str, ParagraphStyle]) -> ListFlowable:
    flow_items = [
        ListItem(Paragraph(_inline(item), styles["bullet"]), leftIndent=12)
        for item in items
    ]
    return ListFlowable(
        flow_items,
        bulletType="1" if ordered else "bullet",
        start="1" if ordered else "circle",
        leftIndent=20,
        bulletFontName="Helvetica-Bold",
        bulletFontSize=8,
        bulletColor=TEAL,
        spaceAfter=7,
    )


def _parse(source: Path, styles: dict[str, ParagraphStyle], width: float) -> tuple[str, list]:
    lines = source.read_text(encoding="utf-8").splitlines()
    story: list = []
    title = lines[0].removeprefix("# ").strip()
    index = 0
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            story.append(Paragraph(_inline(" ".join(paragraph)), styles["body"]))
            paragraph.clear()

    while index < len(lines):
        line = lines[index].rstrip()
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            index += 1
            continue
        if stripped == "<!-- PAGE BREAK -->":
            flush_paragraph()
            story.append(PageBreak())
            index += 1
            continue
        if stripped.startswith("```"):
            flush_paragraph()
            code_lines: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            code = "<br/>".join(escape(value).replace(" ", "&nbsp;") for value in code_lines)
            box = Table([[Paragraph(code, styles["code"])]], colWidths=[width])
            box.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F6F7")),
                        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                        ("LEFTPADDING", (0, 0), (-1, -1), 8),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                        ("TOPPADDING", (0, 0), (-1, -1), 7),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ]
                )
            )
            story.extend([box, Spacer(1, 7)])
            index += 1
            continue
        if stripped.startswith("|"):
            flush_paragraph()
            table_lines: list[str] = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                table_lines.append(lines[index].strip())
                index += 1
            rows = [
                [cell.strip() for cell in value.strip("|").split("|")]
                for value in table_lines
            ]
            if len(rows) > 1 and all(set(cell) <= {"-", ":"} for cell in rows[1]):
                rows.pop(1)
            story.append(
                KeepTogether([_table(rows, styles, width), Spacer(1, 8)])
            )
            continue
        if stripped.startswith("- ") or re.match(r"\d+\. ", stripped):
            flush_paragraph()
            ordered = bool(re.match(r"\d+\. ", stripped))
            items: list[str] = []
            while index < len(lines):
                candidate = lines[index].strip()
                match = re.match(r"\d+\. (.+)", candidate) if ordered else None
                if ordered and match:
                    items.append(match.group(1))
                elif not ordered and candidate.startswith("- "):
                    items.append(candidate[2:])
                else:
                    break
                index += 1
            story.append(_list(items, ordered, styles))
            continue
        if stripped.startswith("> "):
            flush_paragraph()
            message = stripped[2:]
            background = PALE_GOLD if message.startswith(("IMPORTANT", "DO NOT")) else PALE_TEAL
            accent = GOLD if background == PALE_GOLD else TEAL
            callout = Table([[Paragraph(_inline(message), styles["callout"])]], colWidths=[width])
            callout.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), background),
                        ("LINEBEFORE", (0, 0), (0, -1), 4, accent),
                        ("LEFTPADDING", (0, 0), (-1, -1), 10),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                        ("TOPPADDING", (0, 0), (-1, -1), 8),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ]
                )
            )
            story.extend([callout, Spacer(1, 8)])
            index += 1
            continue
        if stripped.startswith("# "):
            flush_paragraph()
            story.append(Paragraph(_inline(stripped[2:]), styles["title"]))
            index += 1
            continue
        if stripped.startswith("## "):
            flush_paragraph()
            style = styles["subtitle"] if len(story) == 1 else styles["h2"]
            story.append(Paragraph(_inline(stripped[3:]), style))
            index += 1
            continue
        if stripped.startswith("### "):
            flush_paragraph()
            story.append(Paragraph(_inline(stripped[4:]), styles["h3"]))
            index += 1
            continue
        paragraph.append(stripped)
        index += 1
    flush_paragraph()
    return title, story


def _page_decorator(title: str):
    def decorate(canvas, doc) -> None:
        canvas.saveState()
        page_width, page_height = letter
        canvas.setFillColor(NAVY)
        canvas.rect(0, page_height - 0.22 * inch, page_width, 0.22 * inch, fill=1, stroke=0)
        canvas.setStrokeColor(LINE)
        canvas.line(0.65 * inch, 0.52 * inch, page_width - 0.65 * inch, 0.52 * inch)
        canvas.setFont("Helvetica", 7.3)
        canvas.setFillColor(MUTED)
        canvas.drawString(0.65 * inch, 0.31 * inch, "RealBooks plain-language guide")
        canvas.drawRightString(
            page_width - 0.65 * inch,
            0.31 * inch,
            f"{title}  |  Page {doc.page}",
        )
        canvas.restoreState()

    return decorate


def build(source: Path, destination: Path) -> None:
    styles = _styles()
    destination.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(destination),
        pagesize=letter,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.7 * inch,
        title=source.stem.replace("_", " ").title(),
        author="RealBooks",
        subject="Plain-language calculator and model governance instructions",
    )
    title, story = _parse(source, styles, document.width)
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "Current policy snapshot: 2026-08-26. Always verify the versioned policy files before making a change.",
            styles["small"],
        )
    )
    decorator = _page_decorator(title)
    document.build(story, onFirstPage=decorator, onLaterPages=decorator)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Build PDFs and verify that both expected outputs exist and are non-empty.",
    )
    args = parser.parse_args()
    for source, destination in GUIDES.items():
        build(source, destination)
        if not destination.is_file() or destination.stat().st_size < 1024:
            raise RuntimeError(f"PDF build failed: {destination}")
        print(f"Wrote {destination.relative_to(ROOT)}")
    if args.check:
        print("Plain-language PDF guides are current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
