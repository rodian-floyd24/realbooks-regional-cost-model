import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Presentation, PresentationFile } from "@oai/artifact-tool";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const OUT = path.join(ROOT, "final_submission", "slide_RayOdian.pptx");
const QA = path.join(ROOT, "build", "final_submission", "deck_qa_scope_first");
const deck = Presentation.create({ slideSize: { width: 1280, height: 720 } });

const C = { ink: "#132A3A", blue: "#2F6B9A", cyan: "#36A7C7", pale: "#EAF3F7", panel: "#F2F4F7", mid: "#66717C", rule: "#B8C3CB", white: "#FFFFFF", red: "#B74E4E", green: "#2E7D6B" };
const FONT = "Arial";

function box(slide, x, y, w, h, fill = "none", line = "none", radius = false) {
  return slide.shapes.add({ geometry: radius ? "roundRect" : "rect", position: { left: x, top: y, width: w, height: h }, fill, line: { style: "solid", fill: line, width: line === "none" ? 0 : 1 }, ...(radius ? { borderRadius: "rounded-lg" } : {}) });
}

function text(slide, value, x, y, w, h, size = 20, color = C.ink, bold = false, align = "left") {
  const s = slide.shapes.add({ geometry: "textbox", position: { left: x, top: y, width: w, height: h }, fill: "none", line: { style: "solid", fill: "none", width: 0 } });
  s.text = value;
  s.text.style = { fontFamily: FONT, fontSize: size, color, bold, alignment: align, verticalAlignment: "middle" };
  return s;
}

function line(slide, x, y, w, color = C.rule, width = 2) {
  return slide.shapes.add({ geometry: "rect", position: { left: x, top: y, width: w, height: width }, fill: color, line: { style: "solid", fill: color, width: 0 } });
}

function header(slide, title, num, eyebrow = "REALBOOKS INDUSTRY PRACTICUM") {
  text(slide, eyebrow, 64, 28, 600, 24, 12, C.cyan, true);
  text(slide, title, 64, 66, 1100, 62, 38, C.ink, true);
  text(slide, String(num).padStart(2, "0"), 1180, 34, 36, 20, 12, C.mid, true, "right");
  line(slide, 64, 139, 1152, C.rule, 1);
}

function footer(slide, claim) {
  line(slide, 64, 660, 1152, C.rule, 1);
  text(slide, claim, 64, 670, 1090, 28, 15, C.blue, true);
}

function bullet(slide, value, x, y, w, size = 20, color = C.ink) {
  text(slide, "•", x, y, 20, 34, size + 2, C.cyan, true);
  text(slide, value, x + 28, y, w - 28, 42, size, color, false);
}

function note(slide, body, sources) {
  slide.speakerNotes.textFrame.setText(`${body}\n\n[Sources]\n${sources.map(s => `- ${s}`).join("\n")}`);
}

// 1 - cover
{
  const s = deck.slides.add(); s.background.fill = C.white;
  box(s, 864, 0, 416, 720, C.pale, "none");
  box(s, 928, 118, 204, 204, C.cyan, "none");
  box(s, 1040, 230, 176, 176, C.blue, "none");
  box(s, 880, 440, 290, 12, C.ink, "none");
  text(s, "REALBOOKS  /  INDUSTRY PRACTICUM", 64, 58, 600, 28, 13, C.cyan, true);
  text(s, "A Scope-First\nProperty Rehab Calculator", 64, 170, 720, 178, 54, C.ink, true);
  text(s, "Controlled scopes, conservative geography, and a traceable path to real outcomes", 64, 370, 680, 76, 24, C.blue, false);
  text(s, "Raymond Odian-Floyd  |  M.S. Data Science  |  New College of Florida\nRealBooks  |  Summer 2026", 64, 570, 700, 70, 17, C.mid, false);
  note(s, "Open with the operational outcome: the primary product is now a property calculator built from controlled work scopes. Geography is deliberately conservative, and future pricing influence depends on linked, reviewed outcomes.", ["Repository: README.md", "Repository: docs/PROPERTY_ESTIMATOR_WORKFLOW.md", "Repository: docs/adr/0016-predefined-scope-catalog-and-feedback.md"]);
}

// 2 - direction
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "The product direction became scope-first", 2);
  text(s, "MOVE AWAY FROM", 78, 184, 480, 34, 17, C.red, true);
  line(s, 78, 229, 480, C.red, 3);
  bullet(s, "ZIP-level prices without local outcomes", 78, 258, 470, 19);
  bullet(s, "Whole-property square footage as primary input", 78, 315, 470, 19);
  bullet(s, "Complex models that cannot explain a line item", 78, 372, 470, 19);
  text(s, "BUILD AROUND", 682, 184, 480, 34, 17, C.green, true);
  line(s, 682, 229, 480, C.green, 3);
  bullet(s, "Controlled rehab scopes", 682, 258, 470, 19);
  bullet(s, "Explicit quantities and units", 682, 315, 470, 19);
  bullet(s, "Reviewed outcomes that improve future versions", 682, 372, 470, 19);
  box(s, 78, 500, 1084, 96, C.pale, "none");
  text(s, "PRODUCT CONTRACT", 102, 518, 220, 26, 15, C.blue, true);
  text(s, "Known work + visible assumptions + immutable versions + human promotion", 320, 510, 808, 52, 26, C.ink, true);
  footer(s, "The calculator now matches the July 27 and August 5 direction.");
  note(s, "Explain the simplification decision. The system does not invent ZIP-level precision; it starts from known work, keeps geography broad, and allows reviewed live outcomes to replace static influence gradually.", ["Repository: docs/reports/checkin_alignment_2026-08-05.md", "Repository: docs/adr/0016-predefined-scope-catalog-and-credibility-feedback.md", "Repository: docs/adr/0017-static-geography-scope-evidence-and-dynamic-transition.md"]);
}

// 3 - scope catalog
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "Fifty-six controlled scopes create a reviewable budget", 3);
  const xs = [64, 348, 632, 916];
  const stats = [["56", "controlled rehab\nscopes"], ["67", "Florida counties\nassigned"], ["7", "coarse Florida\npricing zones"], ["50", "provisional state\nmultipliers"]];
  stats.forEach((v, i) => { box(s, xs[i], 188, 244, 158, i === 3 ? C.pale : C.panel, "none"); text(s, v[0], xs[i] + 18, 205, 208, 62, 40, i === 3 ? C.blue : C.ink, true); text(s, v[1], xs[i] + 18, 275, 208, 52, 17, C.mid); });
  text(s, "EVERY SCOPE DEFINES", 80, 405, 250, 28, 16, C.cyan, true);
  text(s, "Component, action, labor trade, material class, quantity basis, unit, and source lineage", 80, 440, 470, 72, 21, C.ink, true);
  text(s, "EVERY ESTIMATE RETAINS", 650, 405, 300, 28, 16, C.blue, true);
  text(s, "Selected work, quantity, unit, location result, price versions, warnings, and manual deltas", 650, 440, 470, 72, 21, C.ink, true);
  text(s, "WHOLE-PROPERTY SQUARE FOOTAGE", 80, 545, 360, 28, 16, C.mid, true);
  text(s, "Diagnostic only; it does not silently change unrelated scopes.", 80, 580, 1040, 38, 22, C.ink, true);
  footer(s, "The estimate is explainable because every dollar begins with a visible scope and quantity.");
  note(s, "The current property surface uses the Faster Freedom catalog with 56 reusable scopes. The catalog is a planning foundation, not proof of local accuracy. Explicit scope, quantity, and unit replace whole-property square footage as the dominant input.", ["Repository: data/reference/faster_freedom_scope_catalog.csv", "Repository: docs/PROPERTY_ESTIMATOR_WORKFLOW.md", "Repository: docs/adr/0018-construction-taxonomy-and-median-hierarchy.md"]);
}

// 4 - user workflow
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "A user builds an explainable budget in four steps", 4);
  const items = [
    ["ADD PROPERTY", "Enter property basics", "Only construction details that can affect selected work are retained."],
    ["CHOOSE WORK", "Select scopes and quantities", "Fixed jobs do not depend on whole-property square footage."],
    ["REVIEW BUDGET", "Inspect range and fallback", "Overrides preserve the original amount, delta, reason, and time."],
    ["SAVE EVIDENCE", "Freeze the exact version", "The estimate can later link to bid, contract, change order, and final cost."],
  ];
  items.forEach((v, i) => { const y = 180 + i * 104; text(s, String(i + 1).padStart(2, "0"), 70, y, 44, 36, 18, C.cyan, true); text(s, v[0], 130, y, 165, 32, 15, C.mid, true); text(s, v[1], 310, y - 2, 350, 38, 22, C.ink, true); text(s, v[2], 700, y - 2, 480, 48, 18, C.mid); line(s, 130, y + 64, 1050, C.rule, 1); });
  footer(s, "One property estimate becomes one traceable record, not an unversioned spreadsheet total.");
  note(s, "Demo the default property calculator in this order. Stress that a changed input invalidates the stale result, manual overrides remain separate from the system amount, and every saved estimate retains its contract and pricing versions.", ["Repository: app/demo_streamlit_app.py", "Repository: docs/PROPERTY_ESTIMATOR_WORKFLOW.md", "Repository: docs/architecture/property_estimate_persistence.md"]);
}

// 5 - geography
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "Location resolves through a conservative hierarchy", 5);
  const labels = [["ZIP INPUT", C.cyan], ["COUNTY IDENTITY", C.blue], ["FLORIDA ZONE", C.ink], ["STATE PRIOR", C.green]];
  labels.forEach((v, i) => { const x = 64 + i * 294; box(s, x, 210, 250, 130, C.panel, "none"); box(s, x, 210, 250, 10, v[1], "none"); text(s, v[0], x + 18, 235, 214, 70, 21, v[1], true, "center"); if (i < 3) text(s, "→", x + 250, 245, 44, 50, 30, C.rule, true, "center"); });
  text(s, "FLORIDA", 90, 420, 220, 28, 15, C.cyan, true);
  text(s, "All 67 counties map to seven coarse zones.", 90, 455, 460, 48, 22, C.ink, true);
  text(s, "OUTSIDE FLORIDA", 650, 420, 260, 28, 15, C.blue, true);
  text(s, "A provisional state multiplier supplies broad variance.", 650, 455, 470, 48, 22, C.ink, true);
  box(s, 90, 550, 1020, 64, C.pale, "none");
  text(s, "Identity is implemented; local price effects are not yet validated.", 112, 560, 976, 44, 23, C.blue, true, "center");
  footer(s, "County assignment and pricing approval are separate decisions.");
  note(s, "Florida uses county-based zones rather than ZIP-level pricing zones. All current Florida zone multipliers remain 1.00 pending stakeholder review and local evidence. Outside Florida, state values are provisional benchmark adjustments.", ["Repository: data/reference/florida_county_pricing_zones.v1.csv", "Repository: data/reference/florida_rebased_state_multipliers.v1.csv", "Repository: docs/reports/checkin_alignment_2026-08-05.md"]);
}

// 6 - limitations
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "The limitations are explicit", 6);
  const items = [
    ["01", "SEVEN-ZIP RUNTIME", "The official national HUD-USPS artifact is unavailable."],
    ["02", "COUNTY REVIEW", "Florida assignments await stakeholder approval."],
    ["03", "NEUTRAL FLORIDA", "Every Florida zone multiplier is fixed at 1.00."],
    ["04", "PROVISIONAL STATES", "State multipliers are benchmark adjustments, not local truth."],
    ["05", "ZERO OUTCOMES", "No eligible completed prospective outcome exists."],
    ["06", "NO ACCURACY CLAIM", "No demonstrated local accuracy advantage is claimed."],
  ];
  items.forEach((v, i) => {
    const col = i % 2, row = Math.floor(i / 2), x = 72 + col * 590, y = 176 + row * 132;
    text(s, v[0], x, y, 46, 36, 18, C.cyan, true);
    text(s, v[1], x + 60, y, 250, 28, 15, C.blue, true);
    text(s, v[2], x + 60, y + 34, 465, 60, 19, C.ink, true);
    line(s, x + 60, y + 106, 465, C.rule, 1);
  });
  footer(s, "These are controlled pilot boundaries, not hidden implementation details.");
  note(s, "State every boundary plainly. The seven-ZIP subset remains active until the authenticated HUD-USPS 2022 Q4 artifact is acquired. County mappings are technically complete but not stakeholder-approved. No prospective accuracy or superiority statement is permitted.", ["Repository: data/reference/hud_usps_zip_county_crosswalk.manifest.json", "Repository: data/reference/property_pricing_contract.v1.json", "Repository: docs/reports/checkin_alignment_2026-08-05.md"]);
}

// 7 - operational workflow
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "The main contribution is the operational lifecycle", 7);
  const labels = ["SCOPE", "ESTIMATE", "OVERRIDE", "BID", "CONTRACT", "CHANGE", "FINAL PAID", "REVIEW"];
  labels.forEach((v, i) => {
    const row = Math.floor(i / 4), col = i % 4, x = 68 + col * 296, y = 190 + row * 190;
    box(s, x, y, 238, 106, i === 7 ? C.pale : C.panel, "none");
    text(s, String(i + 1).padStart(2, "0"), x + 16, y + 16, 42, 24, 14, C.cyan, true);
    text(s, v, x + 55, y + 26, 165, 48, 20, i === 7 ? C.blue : C.ink, true, "center");
    if (col < 3) text(s, "→", x + 240, y + 28, 54, 44, 26, C.rule, true, "center");
  });
  text(s, "Original estimates are immutable. Scope growth and manual decisions remain visible instead of rewriting history.", 92, 555, 1096, 58, 22, C.blue, true, "center");
  footer(s, "Only a reviewed final-paid outcome can earn strong future pricing influence.");
  note(s, "Walk through the lifecycle in order: controlled scope and quantity, frozen estimate, user budget override, comparable bid, approved contract, change order, reconciled final-paid actual, and governed review. Approved scope growth is separated from original-scope pricing error.", ["Repository: docs/OPERATIONAL_ACCURACY_LOOP.md", "Repository: docs/adr/0019-frozen-product-contract-and-operational-learning.md", "Repository: src/realbooks_cost_model/evaluation/property_operations.py"]);
}

// 8 - governance and verification
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "Governance makes the workflow repeatable", 8);
  const adrs = [
    ["ADR 0016", "Predefined scope catalog + feedback"],
    ["ADR 0017", "Broad-geography priors + transition"],
    ["ADR 0018", "Construction taxonomy + price hierarchy"],
    ["ADR 0019", "Frozen contract + operational learning"],
  ];
  adrs.forEach((v, i) => {
    const x = 72 + (i % 2) * 588, y = 184 + Math.floor(i / 2) * 132;
    box(s, x, y, 520, 100, i === 3 ? C.pale : C.panel, "none");
    text(s, v[0], x + 22, y + 17, 120, 28, 16, C.cyan, true);
    text(s, v[1], x + 22, y + 48, 472, 38, 20, C.ink, true);
  });
  line(s, 72, 480, 1136, C.rule, 1);
  text(s, "1,252", 105, 510, 220, 68, 46, C.blue, true, "center");
  text(s, "explicitly defined test functions", 92, 580, 248, 34, 18, C.mid, true, "center");
  text(s, "158", 525, 510, 220, 68, 46, C.cyan, true, "center");
  text(s, "test modules", 510, 580, 250, 34, 18, C.mid, true, "center");
  text(s, "HUMAN PROMOTION", 875, 520, 260, 28, 16, C.green, true, "center");
  text(s, "No automatic retraining", 850, 557, 310, 46, 23, C.ink, true, "center");
  footer(s, "The static count is stated precisely; it is not presented as a runtime pass count.");
  note(s, "The repository currently contains 1,252 explicitly defined test functions across 158 modules before parametrized expansion. The final runtime result is recorded in the repository check-in record after the full pytest run. Model or price changes still require explicit human promotion.", ["Repository: tests/", "Repository: docs/adr/0016-predefined-scope-catalog-and-credibility-feedback.md", "Repository: docs/adr/0017-static-geography-scope-evidence-and-dynamic-transition.md", "Repository: docs/adr/0018-construction-taxonomy-and-median-hierarchy.md", "Repository: docs/adr/0019-frozen-product-contract-and-operational-learning.md"]);
}

// 9 - readiness
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "The framework is aligned; the pilot is not finished", 9);
  text(s, "READY NOW", 86, 184, 470, 34, 18, C.green, true); line(s, 86, 229, 470, C.green, 3);
  ["Scope-first property workflow", "Versioned estimates and exports", "Append-only operational lifecycle", "Evidence and promotion guardrails"].forEach((v, i) => bullet(s, v, 86, 258 + i * 57, 460, 19));
  text(s, "REQUIRED NEXT", 692, 184, 470, 34, 18, C.red, true); line(s, 692, 229, 470, C.red, 3);
  ["Official national ZIP-county artifact", "Stakeholder approval of Florida zones", "Production property/project linkage", "Reviewed final-paid outcomes"].forEach((v, i) => bullet(s, v, 692, 258 + i * 57, 460, 19));
  box(s, 86, 525, 1076, 86, C.pale, "none");
  text(s, "NEXT MILESTONE", 110, 544, 220, 28, 15, C.blue, true);
  text(s, "Operational adoption and prospective capture", 340, 535, 785, 46, 27, C.ink, true);
  footer(s, "The next gain comes from linked real outcomes, not another ungrounded model.");
  note(s, "Separate technical readiness from evidence readiness. The property workflow is ready for controlled internal planning, but national ZIP coverage, stakeholder zone approval, production linkage, and completed outcomes are still outstanding.", ["Repository: docs/reports/checkin_alignment_2026-08-05.md", "Repository: data/reference/property_pricing_contract.v1.json", "Repository: docs/OPERATIONAL_ACCURACY_LOOP.md"]);
}

// 10 - close
{
  const s = deck.slides.add(); s.background.fill = C.white; header(s, "The practicum delivered a path from prior to evidence", 10);
  const conclusions = [["01", "Start with controlled scopes, quantities, and units."], ["02", "Resolve geography conservatively and retain provenance."], ["03", "Keep every budget decision linked and versioned."], ["04", "Let only reviewed real outcomes improve future prices."]];
  conclusions.forEach((v, i) => { const y = 178 + i * 90; text(s, v[0], 82, y, 60, 46, 20, C.cyan, true); text(s, v[1], 165, y - 2, 980, 52, 25, C.ink, true); line(s, 165, y + 59, 980, C.rule, 1); });
  box(s, 70, 565, 1110, 74, C.pale, "none"); text(s, "FINAL DELIVERABLE", 94, 579, 220, 24, 15, C.blue, true); text(s, "An explainable property calculator and the operational infrastructure to learn from outcomes.", 315, 575, 830, 42, 22, C.ink, true);
  footer(s, "Useful now for controlled planning; designed to become accurate through reviewed evidence.");
  note(s, "Close on the product and the boundary. The calculator is useful because scope, assumptions, geography, versions, and overrides are visible. Accuracy improvement is a future evidence process, not a claim embedded in today's priors.", ["Repository: README.md", "Repository: docs/OPERATIONAL_ACCURACY_LOOP.md", "Repository: docs/adr/0019-frozen-product-contract-and-operational-learning.md"]);
}

await fs.mkdir(QA, { recursive: true });
for (const [i, slide] of deck.slides.items.entries()) {
  const png = await deck.export({ slide, format: "png", scale: 1 });
  await fs.writeFile(`${QA}/slide-${String(i + 1).padStart(2, "0")}.png`, new Uint8Array(await png.arrayBuffer()));
  const layout = await slide.export({ format: "layout" });
  await fs.writeFile(`${QA}/slide-${String(i + 1).padStart(2, "0")}.layout.json`, await layout.text());
}
const montage = await deck.export({ format: "webp", montage: true, scale: 1 });
await fs.writeFile(`${QA}/montage.webp`, new Uint8Array(await montage.arrayBuffer()));
const pptx = await PresentationFile.exportPptx(deck);
await pptx.save(OUT);
