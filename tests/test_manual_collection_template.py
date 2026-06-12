import csv

from realbooks_cost_model.external.angies_list_schema import (
    ANGIES_LIST_MANUAL_COLLECTION_COLUMNS,
)
from realbooks_cost_model.external.manual_collection_template import (
    ANGIES_LIST_LOCAL_WORKLIST_COLUMNS,
    default_template_path,
    generate_angies_list_local_market_worklist,
    generate_angies_list_manual_collection_template,
    generate_angies_list_manual_template,
)


def test_generate_angies_list_manual_template_writes_header_only(tmp_path):
    output_path = tmp_path / "angies_template.csv"

    generated_path = generate_angies_list_manual_template(output_path)

    assert generated_path == output_path
    assert output_path.exists()

    lines = output_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert lines[0].split(",") == ANGIES_LIST_MANUAL_COLLECTION_COLUMNS


def test_generate_template_creates_parent_directories(tmp_path):
    output_path = tmp_path / "nested" / "tables" / "template.csv"

    generate_angies_list_manual_template(output_path)

    assert output_path.exists()


def test_generate_angies_list_manual_collection_template_alias(tmp_path):
    output_path = tmp_path / "template.csv"

    generated_path = generate_angies_list_manual_collection_template(output_path)

    assert generated_path == output_path
    assert output_path.exists()


def test_default_template_path_points_to_outputs_tables():
    path = default_template_path()

    assert path.name == "angies_list_manual_collection_template.csv"
    assert "outputs" in path.parts
    assert "tables" in path.parts


def test_generate_angies_list_local_market_worklist_writes_target_rows(tmp_path):
    output_path = tmp_path / "local_worklist.csv"

    generated_path = generate_angies_list_local_market_worklist(output_path)

    assert generated_path == output_path
    rows = list(csv.DictReader(output_path.read_text(encoding="utf-8").splitlines()))

    assert len(rows) == 27
    assert rows[0].keys() == set(ANGIES_LIST_LOCAL_WORKLIST_COLUMNS)
    assert {row["city"] for row in rows} == {"Sarasota", "Venice", "Bradenton"}
    assert {row["state"] for row in rows} == {"FL"}
    assert {row["collection_status"] for row in rows} == {"not_collected"}
    assert all(row["reported_low_price"] == "" for row in rows)
    assert all(row["reported_median_price"] == "" for row in rows)
    assert all(row["reported_high_price"] == "" for row in rows)


def test_generate_angies_list_local_market_worklist_accepts_custom_scope(tmp_path):
    output_path = tmp_path / "custom_worklist.csv"

    generate_angies_list_local_market_worklist(
        output_path,
        markets=[("Sarasota", "FL")],
        scopes=[("kitchen", "kitchen remodel")],
    )

    rows = list(csv.DictReader(output_path.read_text(encoding="utf-8").splitlines()))

    assert rows == [
        {
            "service_category": "kitchen",
            "sub_category": "kitchen remodel",
            "city": "Sarasota",
            "state": "FL",
            "zip_code": "",
            "reported_low_price": "",
            "reported_median_price": "",
            "reported_high_price": "",
            "source_name": "Angi",
            "source_url": "",
            "collection_date": "",
            "notes": (
                "Manual collection target only; do not scrape. "
                "Record only approved public high-level benchmark fields."
            ),
            "collection_status": "not_collected",
        }
    ]
