import re
from datetime import datetime

def clean_amount(val) -> float | None:
    if not val:
        return None
    try:
        if isinstance(val, str):
            val = val.replace("$", "").replace(",", "").strip()
            if not val:
                return None
        return float(val)
    except ValueError:
        return None

def normalize_date(val) -> datetime | None:
    if not val:
        return None
    try:
        # Try ISO first
        return datetime.fromisoformat(str(val)).date()
    except ValueError:
        pass
    try:
        # Try mm/dd/yyyy
        return datetime.strptime(str(val), "%m/%d/%Y").date()
    except ValueError:
        return None

def categorize_item(desc: str) -> str:
    desc_lower = str(desc).lower()
    
    if "vinyl plank" in desc_lower or "lvp" in desc_lower or "laminate" in desc_lower or "floor" in desc_lower or "carpet" in desc_lower:
        return "flooring_install"
    if "drywall" in desc_lower or "sheetrock" in desc_lower:
        return "drywall_install"
    if "paint" in desc_lower:
        return "painting"
    if "ac " in desc_lower or "hvac" in desc_lower:
        return "hvac_replacement"
    if "water heater" in desc_lower or "plumb" in desc_lower or "toilet" in desc_lower or "leak" in desc_lower:
        return "plumbing_repair"
        
    return "other"
