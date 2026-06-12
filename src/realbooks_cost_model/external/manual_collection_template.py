import csv
from pathlib import Path

from realbooks_cost_model.external.angies_list_schema import (
    ANGIES_LIST_MANUAL_COLLECTION_COLUMNS,
)

ANGIES_LIST_LOCAL_WORKLIST_COLUMNS = [
    *ANGIES_LIST_MANUAL_COLLECTION_COLUMNS,
    "collection_status",
]

DEFAULT_LOCAL_MARKETS = [
    ("Sarasota", "FL"),
    ("Venice", "FL"),
    ("Bradenton", "FL"),
]

DEFAULT_REMODEL_WORKLIST_SCOPES = [
    ("kitchen", "kitchen remodel"),
    ("bathroom", "bathroom remodel"),
    ("flooring", "vinyl flooring installation"),
    ("painting", "interior painting"),
    ("drywall", "drywall installation"),
    ("roofing", "roof replacement"),
    ("plumbing", "water heater replacement"),
    ("hvac", "hvac replacement"),
    ("electrical", "electrical repair"),
]


def default_template_path() -> Path:
    """Return the repository default path for the empty manual template."""
    return (
        Path(__file__).resolve().parents[3]
        / "outputs"
        / "tables"
        / "angies_list_manual_collection_template.csv"
    )


DEFAULT_TEMPLATE_PATH = default_template_path()


def default_local_market_worklist_path() -> Path:
    """Return the default path for the Sarasota-area manual collection worklist."""
    return (
        Path(__file__).resolve().parents[3]
        / "outputs"
        / "tables"
        / "angies_list_sarasota_venice_bradenton_worklist.csv"
    )


DEFAULT_LOCAL_MARKET_WORKLIST_PATH = default_local_market_worklist_path()


def generate_angies_list_manual_template(
    output_path: str | Path = DEFAULT_TEMPLATE_PATH,
) -> Path:
    """
    Generate an empty Angie’s List manual collection CSV template.

    The file contains headers only and no scraped or real pricing data. ZIP
    codes are represented by a text-compatible `zip_code` column so collectors
    can preserve leading zeros.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(ANGIES_LIST_MANUAL_COLLECTION_COLUMNS)

    return path


def generate_angies_list_manual_collection_template(
    output_path: str | Path = DEFAULT_TEMPLATE_PATH,
) -> Path:
    """Backward-compatible alias for the manual collection template generator."""
    return generate_angies_list_manual_template(output_path)


def generate_angies_list_local_market_worklist(
    output_path: str | Path = DEFAULT_LOCAL_MARKET_WORKLIST_PATH,
    markets: list[tuple[str, str]] | None = None,
    scopes: list[tuple[str, str]] | None = None,
) -> Path:
    """
    Generate a manual-review worklist for Sarasota-area remodel benchmarks.

    This file is a collection queue, not benchmark data. It intentionally leaves
    prices, source URLs, collection dates, and ZIP codes blank until a reviewer
    confirms that the source and fields are legally permitted to record.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    selected_markets = markets if markets is not None else DEFAULT_LOCAL_MARKETS
    selected_scopes = scopes if scopes is not None else DEFAULT_REMODEL_WORKLIST_SCOPES

    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=ANGIES_LIST_LOCAL_WORKLIST_COLUMNS)
        writer.writeheader()

        for city, state in selected_markets:
            for service_category, sub_category in selected_scopes:
                writer.writerow(
                    {
                        "service_category": service_category,
                        "sub_category": sub_category,
                        "city": city,
                        "state": state,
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
                )

    return path


if __name__ == "__main__":
    generate_angies_list_manual_template()
    generate_angies_list_local_market_worklist()
