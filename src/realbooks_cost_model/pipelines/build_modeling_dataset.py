import pandas as pd
from pathlib import Path
from realbooks_cost_model.features.normalization import clean_amount, normalize_date, categorize_item
from realbooks_cost_model.data.schema import CanonicalTransaction
from pydantic import ValidationError
from realbooks_cost_model.data.validators import normalize_optional_zip_code
from realbooks_cost_model.geo.zipcodes import inherit_zone_from_nearest_zip

def build_dataset(input_csv: str | Path, output_csv: str | Path):
    input_path = Path(input_csv)
    output_path = Path(output_csv)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    df_raw = pd.read_csv(input_path, dtype=str)
    
    canonical_records = []
    
    # Pre-load zones if we want to do zone mapping. But MVP zones.py might not have all FL zips.
    # We will map zones here using what we have.
    
    for _, row in df_raw.iterrows():
        amt = clean_amount(row.get("amount"))
        if amt is None or amt <= 0:
            status = "failed_invalid_amount"
            amt = 0.0 # Will fail schema if negative, but None needs to be handled.
        elif amt > 20000: # Simple outlier heuristic for MVP
            status = "warning_high_amount"
        else:
            status = "passed"
            
        zip_str = None
        try:
            zip_str = normalize_optional_zip_code(row.get("location_zip"))
        except ValueError:
            pass
            
        # Try to map zone
        zone = None
        county = None
        if zip_str:
            # We can use inherit_zone_from_nearest_zip but it returns just string.
            # In MVP, zones.py has get_zone_for_zip.
            try:
                from realbooks_cost_model.geo.zones import get_zone_for_zip
                z = get_zone_for_zip(zip_str)
                if z:
                    zone = z.name
                    county = z.counties[0] if z.counties else None
            except ImportError:
                pass
                
        # If still None, just keep it None
        state_str = row.get("state_cd", "FL")
        if state_str.lower() in ("fl", "florida"):
            state_str = "FL"
            
        cat = categorize_item(row.get("description", ""))
            
        try:
            record = CanonicalTransaction(
                record_id=row.get("transaction_id", "unknown"),
                project_id=row.get("project_name"),
                item_name_raw=row.get("description", ""),
                item_category=cat,
                zip_code=zip_str,
                county=county,
                state=state_str,
                regional_cost_zone=zone,
                observed_cost=amt if amt > 0 else 0, # Hack for schema if amt is bad
                project_date=normalize_date(row.get("date")),
                source_type="internal_realbooks",
                source_name="aaron_historical",
                validation_status=status
            )
            # Only keep passed or warning
            if "failed" not in status:
                canonical_records.append(record.model_dump(mode="json"))
        except ValidationError:
            pass # Drop invalid records
            
    df_clean = pd.DataFrame(canonical_records)
    df_clean.to_csv(output_path, index=False)
    print(f"Built modeling dataset with {len(df_clean)} valid records at {output_path}")

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-csv",
        default="data/raw/aaron_transactions_original.csv",
        help="Raw transaction CSV (project-relative by default).",
    )
    parser.add_argument(
        "--output-csv",
        default="data/processed/modeling_dataset.csv",
        help="Destination for the cleaned modeling dataset.",
    )
    args = parser.parse_args()
    build_dataset(input_csv=args.input_csv, output_csv=args.output_csv)
