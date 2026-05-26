from dataclasses import dataclass


@dataclass(frozen=True)
class Region:
    """Represents a static geographic region used for cost estimation."""
    region_id: str
    state: str
    county: str | None = None
    zip_code: str | None = None
    metro_area: str | None = None


def assign_static_region(
    state: str,
    county: str | None = None,
    zip_code: str | None = None,
    metro_area: str | None = None,
) -> str:
    """
    Assign a simple static region identifier.

    Initial strategy:
    1. Prefer ZIP-level region if available.
    2. Else use county-level region.
    3. Else use metro-level region.
    4. Else use state-level region.
    """
    state_clean = state.strip().upper()

    if zip_code:
        return f"{state_clean}_ZIP_{str(zip_code).strip()}"

    if county:
        county_clean = county.strip().lower().replace(" ", "_")
        return f"{state_clean}_COUNTY_{county_clean}"

    if metro_area:
        metro_clean = metro_area.strip().lower().replace(" ", "_")
        return f"{state_clean}_MSA_{metro_clean}"

    return f"{state_clean}_STATE"
