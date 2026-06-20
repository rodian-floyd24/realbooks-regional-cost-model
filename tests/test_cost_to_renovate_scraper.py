from datetime import date
import importlib.util
from pathlib import Path
import sys

MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "realbooks_cost_model"
    / "external"
    / "cost_to_renovate_scraper.py"
)
SPEC = importlib.util.spec_from_file_location("cost_to_renovate_scraper", MODULE_PATH)
assert SPEC is not None
assert SPEC.loader is not None
cost_to_renovate_scraper = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = cost_to_renovate_scraper
SPEC.loader.exec_module(cost_to_renovate_scraper)

CSV_COLUMNS = cost_to_renovate_scraper.CSV_COLUMNS
build_rows = cost_to_renovate_scraper.build_rows
parse_project_cards = cost_to_renovate_scraper.parse_project_cards


SAMPLE_PROJECTS_HTML = """
<html>
  <body>
    <a href="/projects/kitchen/">
      <h3>Kitchen</h3>
      <p>$500 - $75,000+</p>
    </a>
    <section>
      <a href="/projects/painting-walls/accent-wall-installation/">
        <p>Painting &amp; Walls</p>
        <h3>Accent Wall Installation</h3>
        <span>$900</span>
        <span>avg. cost</span>
        <p>$400 - $2,000</p>
      </a>
      <a href="/projects/electrical/electrical-panel-upgrade/">
        <p>Electrical</p>
        <h3>Electrical Panel Upgrade</h3>
        <span>$3,500</span>
        <span>avg. cost</span>
        <p>$1,500 - $8,000+</p>
      </a>
    </section>
  </body>
</html>
"""


def test_parse_project_cards_returns_rows_from_sample_html():
    cards = parse_project_cards(SAMPLE_PROJECTS_HTML)

    assert len(cards) == 2
    assert cards[0].category == "Painting & Walls"
    assert cards[0].project_name == "Accent Wall Installation"
    assert cards[0].average_cost_text == "$900"
    assert cards[0].range_text == "$400 - $2,000"


def test_build_rows_adds_required_benchmark_provenance_columns():
    cards = parse_project_cards(SAMPLE_PROJECTS_HTML)
    rows = build_rows(cards, collection_date=date(2026, 6, 16))

    assert len(rows) == 2
    row = rows[0]
    for column in CSV_COLUMNS:
        assert column in row

    assert row["source_name"] == "Cost To Renovate"
    assert row["collection_date"] == "2026-06-16"
    assert row["project_category"] == "Painting & Walls"
    assert row["national_average_cost"] == 900
    assert row["low_cost"] == 400
    assert row["high_cost"] == 2000
    assert row["cost_role"] == "benchmark"
    assert row["observed_or_benchmark"] == "benchmark"
    assert row["eligible_for_training_truth"] == "false"
    assert row["eligible_for_geo_validation"] == "false"
    assert row["geography_precision"] == "national"


def test_build_rows_preserves_zip_code_as_string_and_marks_input_only_precision():
    cards = parse_project_cards(SAMPLE_PROJECTS_HTML)
    rows = build_rows(
        cards,
        collection_date=date(2026, 6, 16),
        state="fl",
        zip_code="3301",
        limit=1,
    )

    assert len(rows) == 1
    assert rows[0]["state"] == "FL"
    assert rows[0]["zip_code"] == "03301"
    assert rows[0]["geography_precision"] == "zip_input_only_not_zip_priced"
    assert rows[0]["state_adjusted_cost"] == ""
