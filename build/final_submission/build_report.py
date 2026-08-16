from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "final_submission" / "report_RayOdian.docx"

NAVY = "17324D"
BLUE = "2F6B9A"
CYAN = "36A7C7"
PALE = "EAF3F7"
LIGHT = "F2F4F7"
MID = "66717C"
WHITE = "FFFFFF"
BLACK = "1B2228"


def shade(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=80, start=120, bottom=80, end=120) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for name, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{name}"))
        if node is None:
            node = OxmlElement(f"w:{name}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_table_geometry(table, widths: list[int], indent: int = 120) -> None:
    total = sum(widths)
    table.autofit = False
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), str(indent))
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        for idx, cell in enumerate(row.cells):
            tc_w = cell._tc.get_or_add_tcPr().find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                cell._tc.get_or_add_tcPr().append(tc_w)
            tc_w.set(qn("w:w"), str(widths[idx]))
            tc_w.set(qn("w:type"), "dxa")
            set_cell_margins(cell)


def set_font(run, size=9.3, bold=False, color=BLACK, italic=False, name="Aptos") -> None:
    run.font.name = name
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), name)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)


def add_text(doc, text: str, *, size=9.3, bold=False, color=BLACK, italic=False,
             before=0, after=4, alignment=None, keep=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.05
    p.paragraph_format.keep_with_next = keep
    if alignment is not None:
        p.alignment = alignment
    set_font(p.add_run(text), size=size, bold=bold, color=color, italic=italic)
    return p


def add_bullet(doc, text: str, *, after=2.5):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.28)
    p.paragraph_format.first_line_indent = Inches(-0.16)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.02
    set_font(p.add_run(text), size=8.9)
    return p


def heading(doc, text: str, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    p.paragraph_format.keep_with_next = True
    p.paragraph_format.page_break_before = False
    set_font(p.add_run(text), size=13.5 if level == 1 else 10.5,
             bold=True, color=NAVY if level == 1 else BLUE)
    return p


def add_kicker(doc, page: int, label: str):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    set_font(p.add_run(f"{page:02d}  /  {label.upper()}"), size=7.7, bold=True, color=CYAN)


def add_callout(doc, label: str, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Inches(0.18)
    p.paragraph_format.right_indent = Inches(0.08)
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.05
    p_pr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "18")
    left.set(qn("w:space"), "8")
    left.set(qn("w:color"), CYAN)
    borders.append(left)
    p_pr.append(borders)
    set_font(p.add_run(label + "  "), size=9.2, bold=True, color=BLUE)
    set_font(p.add_run(text), size=9.2, color=BLACK)


def add_table(doc, headers: list[str], rows: list[list[str]], widths: list[int], font_size=7.6):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        shade(cell, NAVY)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        set_font(p.add_run(h), size=font_size, bold=True, color=WHITE)
    set_repeat_table_header(table.rows[0])
    for ridx, row in enumerate(rows):
        cells = table.add_row().cells
        for i, value in enumerate(row):
            if ridx % 2:
                shade(cells[i], LIGHT)
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            set_font(p.add_run(value), size=font_size, color=BLACK)
    set_table_geometry(table, widths)
    return table


def page_break(doc):
    doc.add_page_break()


def build() -> None:
    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.62)
    section.bottom_margin = Inches(0.62)
    section.left_margin = Inches(0.72)
    section.right_margin = Inches(0.72)
    section.header_distance = Inches(0.25)
    section.footer_distance = Inches(0.28)

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Aptos"
    normal.font.size = Pt(9.3)
    normal.font.color.rgb = RGBColor.from_string(BLACK)
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.05
    for name, size, before, after in (("Heading 1", 13.5, 6, 3), ("Heading 2", 10.5, 4, 2)):
        st = styles[name]
        st.font.name = "Aptos Display"
        st.font.size = Pt(size)
        st.font.bold = True
        st.font.color.rgb = RGBColor.from_string(NAVY if name == "Heading 1" else BLUE)
        st.paragraph_format.space_before = Pt(before)
        st.paragraph_format.space_after = Pt(after)
        st.paragraph_format.keep_with_next = True

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_font(header.add_run("REALBOOKS  /  INDUSTRY PRACTICUM"), size=7.2, bold=True, color=MID)
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_font(footer.add_run("Raymond Odian-Floyd  |  Summer 2026"), size=7.2, color=MID)

    # PAGE 1
    add_kicker(doc, 1, "Scope-first product framing")
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    set_font(p.add_run("Development of a Scope-First\nProperty Rehab-Cost Calculator"), size=24, bold=True, color=NAVY, name="Aptos Display")
    add_text(doc, "RealBooks Industry Practicum  |  Raymond Odian-Floyd  |  M.S. Data Science, New College of Florida  |  Summer 2026", size=8.4, color=MID, after=10)
    add_callout(doc, "PRACTICUM OBJECTIVE", "Deliver an explainable property-planning calculator built around controlled rehab scopes, conservative geographic resolution, and a versioned path from estimate to reviewed final-paid outcomes.")
    heading(doc, "Business problem", 1)
    add_text(doc, "RealBooks needs useful rehabilitation and renovation allowances for property planning, budgeting, contractor comparison, and future AI-assisted workflows. The available data cannot yet support a highly granular local model, so the product must make scope, quantity, unit, geography, evidence, and uncertainty visible instead of hiding weak assumptions behind a single price.")
    heading(doc, "Research questions", 2)
    for item in (
        "Can a controlled catalog produce a reviewable multi-scope property budget?",
        "How should ZIP, county, Florida zone, and state priors resolve without claiming unsupported precision?",
        "Which estimate, override, bid, contract, change-order, and final-paid records must remain linked?",
        "What evidence is required before static priors can be replaced by observed market outcomes?",
    ):
        add_bullet(doc, item)
    heading(doc, "Scope of work", 2)
    add_text(doc, "My work included building a 56-scope catalog; explicit quantity and unit calculations; property and location resolution; provisional broad-market adjustments; immutable estimate snapshots; budget overrides; bid, contract, change-order, and final-paid capture; exports; tests; and governance documentation.")
    add_callout(doc, "PAGE 1 TAKEAWAY", "The main contribution is an operational scope-first workflow that can begin with transparent priors and learn only from reviewed, linked outcomes.")

    # PAGE 2
    page_break(doc)
    add_kicker(doc, 2, "Evidence foundation")
    heading(doc, "Separate starting priors from validation evidence", 1)
    add_table(doc,
        ["Evidence source", "Scale", "Role in the system"],
        [
            ["Controlled scope catalog", "56 rehab scopes", "Static planning foundation with quantity and unit basis"],
            ["Historical RealBooks rows", "1,202 canonical rows", "Descriptive proxy evidence; not exact scope validation"],
            ["Public market guides", "23 governed guardrails", "Benchmark priors; never transaction truth"],
            ["Florida county framework", "67 counties / 7 zones", "Identity and routing; price multipliers remain 1.00"],
            ["State benchmark index", "50 provisional rows", "Broad non-Florida adjustment pending local evidence"],
            ["Prospective outcomes", "0 eligible completed", "Required future accuracy and promotion evidence"],
        ], [3000, 1800, 4560], font_size=7.5)
    add_text(doc, "The catalog originated from a St. Louis/Midwest investor workbook and is an unvalidated geographic transfer to the Sarasota operating anchor. Public and synthetic sources remain prior or research evidence, never observed RealBooks outcomes.", size=7.2, color=MID, italic=True, after=5)
    heading(doc, "Processing and governance", 2)
    for item in (
        "Preserved ZIP codes as strings and separated county identity, pricing-zone identity, and state adjustment.",
        "Retained source name, URL, vintage, retrieval date, version, and evidence role for external priors.",
        "Kept historical proxies, public benchmarks, synthetic scenarios, and reviewed outcomes in distinct lanes.",
        "Required stable property/project identifiers and immutable estimate fingerprints before outcome evaluation.",
    ):
        add_bullet(doc, item)
    heading(doc, "What the evidence changed", 2)
    add_text(doc, "Historical billing rows were useful for testing category and subcategory signals, but they usually lacked the exact scope IDs, quantities, units, work actions, finish levels, and stable lifecycle links needed to validate the new property calculator directly.")
    add_text(doc, "CONTROLLED SCOPE   →   QUANTITY + UNIT   →   LOCATION RESOLUTION   →   VERSIONED ALLOWANCE   →   REVIEWED OUTCOME", size=8.1, bold=True, color=BLUE, alignment=WD_ALIGN_PARAGRAPH.CENTER, before=3, after=4)
    add_callout(doc, "KEY INFERENCE", "Better scope and outcome linkage is the clearest path to accuracy; administrative geography alone cannot establish a local price effect.")

    # PAGE 3
    page_break(doc)
    add_kicker(doc, 3, "Scope-first calculator")
    heading(doc, "A property budget built from controlled line items", 1)
    add_text(doc, "The main product surface is a multi-scope property calculator. Users choose work from a finite catalog, enter explicit quantities and units, review the best supported allowance and range, and preserve the exact inputs and versions used. Whole-property square footage is diagnostic and does not silently change unrelated scopes.")
    add_table(doc,
        ["Product layer", "Implemented behavior", "Governance boundary"],
        [
            ["Scope catalog", "56 controlled scopes with action, trade, material class, quantity basis, and unit", "Catalog values are starting priors, not locally validated quotes"],
            ["Line calculation", "Explicit quantity × supported unit allowance; finish and contingency remain visible", "Incomplete source ranges remain labeled incomplete"],
            ["Location", "ZIP resolves to county, Florida zone, state, and retained provenance", "Seven-ZIP runtime subset until the official national artifact is acquired"],
            ["Geographic adjustment", "Florida county zone first, then provisional state, then neutral default", "Florida zones remain 1.00; state multipliers are provisional"],
            ["Property estimate", "Versioned line items, totals, warnings, exports, and immutable local snapshot", "No contractor-quote or demonstrated-accuracy claim"],
            ["Manual review", "Original and replacement line amounts retain signed delta, reason, and timestamp", "Override evidence receives less weight than documented final-paid outcomes"],
        ], [2450, 4250, 2660], font_size=7.25)
    add_text(doc, "The earlier positive-billing median estimator remains a separate observed-event research lane. It informed the need for controlled scope and conservative fallbacks, but it is not the primary property-planning workflow.", size=7.2, color=MID, italic=True, after=5)
    heading(doc, "Geographic strategy", 2)
    add_text(doc, "Florida uses seven coarse county-based zones, while states outside Florida use a broad benchmark multiplier until local evidence supports more detail. County assignment and price validation are deliberately separate decisions.")
    add_callout(doc, "PRODUCT DECISION", "Start from known rehab scopes, keep geography conservative, and require reviewed outcomes before any prior can earn additional pricing influence.")

    # PAGE 4
    page_break(doc)
    add_kicker(doc, 4, "Operational lifecycle")
    heading(doc, "One traceable workflow from scope to final outcome", 1)
    add_text(doc, "Each stage is stored separately so a budget change, contractor bid, approved scope, change order, or final cost cannot rewrite the original estimate. This makes both untouched-system performance and override behavior measurable.")
    heading(doc, "Operational workflow", 2)
    add_text(doc, "56 SCOPES   →   QUANTITY + UNIT   →   LOCATION   →   VERSIONED ESTIMATE   →   BUDGET OVERRIDE   →   BID + CONTRACT   →   CHANGE ORDER   →   FINAL-PAID OUTCOME", size=8.25, bold=True, color=BLUE, alignment=WD_ALIGN_PARAGRAPH.CENTER, before=2, after=5)
    add_table(doc,
        ["System layer", "What it contributes"],
        [
            ["Estimate snapshot", "Exact property, location, selected scopes, quantities, units, prices, warnings, and versions"],
            ["Budget override", "Original amount, replacement amount, signed delta, reason, actor, and timestamp"],
            ["Bid and contract", "Comparable contractor bid and approved original-scope contract remain distinct evidence stages"],
            ["Change order", "Approved scope growth is separated from original-scope pricing error"],
            ["Final-paid outcome", "Documentary final cost is reconciled to the controlled scope before evaluation"],
            ["Promotion review", "Eligible outcomes can change future pricing only through a new human-approved version"],
        ], [2450, 6910], font_size=7.7)
    heading(doc, "Auditability and reproducibility", 2)
    add_text(doc, "The repository currently contains 1,252 explicitly defined test functions across 158 test modules, before parametrized expansion. Version contracts, stale-estimate protection, append-only lifecycle events, exports, and evidence gates are covered by deterministic tests.")
    add_callout(doc, "CURRENT BOUNDARY", "Zero eligible completed prospective outcomes exist. The lifecycle is implemented, but no demonstrated local accuracy advantage is claimed.")

    # PAGE 5
    page_break(doc)
    add_kicker(doc, 5, "Readiness and limitations")
    heading(doc, "Aligned framework; controlled pilot still incomplete", 1)
    findings = [
        ("1  Scope-first workflow implemented", "Fifty-six controlled scopes, explicit quantity and unit inputs, location resolution, versioned estimates, overrides, bids, contracts, change orders, and outcomes now share one governed contract."),
        ("2  Geographic framework implemented conservatively", "All 67 Florida counties map to seven zones; states have provisional multipliers; unresolved cases retain visible fallback and provenance."),
        ("3  Pricing claims remain bounded", "Florida zone multipliers are fixed at 1.00, state multipliers are provisional, and the catalog is not a locally validated contractor quote."),
        ("4  Operational adoption is the next milestone", "Production linkage and reviewed final-paid outcomes are required before the calculator can demonstrate accuracy or earn dynamic market weight."),
    ]
    for title, body in findings:
        add_text(doc, title, size=10.1, bold=True, color=BLUE, before=2, after=1, keep=True)
        add_text(doc, body, size=8.9, after=3)
    heading(doc, "Immediate next actions", 2)
    priorities = [
        "Acquire the official HUD-USPS national ZIP-county artifact and replace the seven-ZIP runtime prototype.",
        "Obtain stakeholder approval for the seven Florida county-zone assignments before changing any zone multiplier.",
        "Connect production property/project identifiers and begin the prospective estimate-to-final-paid workflow.",
        "Review error, underestimation, coverage, override behavior, and drift only after eligible outcomes pass integrity gates.",
    ]
    for item in priorities:
        add_bullet(doc, item, after=2)
    heading(doc, "Limitations", 2)
    add_text(doc, "Runtime ZIP coverage is a seven-ZIP prototype; the national HUD-USPS artifact is unavailable; Florida county assignments await stakeholder approval; Florida zone multipliers remain 1.00; state multipliers are provisional; zero eligible completed prospective outcomes exist; and no local accuracy advantage has been demonstrated.")
    add_callout(doc, "FINAL CONCLUSION", "The practicum delivered an explainable property-planning and learning workflow. Its value today is controlled scope, traceability, and honest uncertainty; its future accuracy depends on production adoption and reviewed real outcomes.")
    add_text(doc, "Governance summary: ADR 0016 - predefined scope catalog and feedback; ADR 0017 - broad-geography priors and transition; ADR 0018 - construction taxonomy and median hierarchy; ADR 0019 - frozen property contract and operational learning.", size=7.1, color=MID, italic=True, before=2, after=0)

    doc.core_properties.title = "Development of a Scope-First Property Rehab-Cost Calculator for RealBooks"
    doc.core_properties.subject = "Industry practicum final report"
    doc.core_properties.author = "Raymond Odian-Floyd"
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)


if __name__ == "__main__":
    build()
