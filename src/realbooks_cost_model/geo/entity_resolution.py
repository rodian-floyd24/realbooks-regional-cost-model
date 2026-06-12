from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from typing import Any
from urllib.parse import urlparse

import pandas as pd

from realbooks_cost_model.geo.location_flags import derive_location_flags, normalize_address_text
from realbooks_cost_model.geo.provider_schema import CanonicalProviderEntity, ProviderListingInstance


BUSINESS_SUFFIX_NOISE = {"llc", "inc", "corporation", "corp", "company", "co"}


def build_canonical_provider_entities(listing_df: pd.DataFrame) -> pd.DataFrame:
    """Build canonical provider entities from listing-instance rows.

    Listing rows are not modified or collapsed in place. This function returns a
    separate canonical-entity table using deterministic exact blocking keys.
    """
    if listing_df.empty:
        return pd.DataFrame(columns=list(CanonicalProviderEntity.model_fields))

    listings = [_validated_listing(row.to_dict()) for _, row in listing_df.iterrows()]
    parent = list(range(len(listings)))
    key_to_index: dict[tuple[str, str], int] = {}

    for index, listing in enumerate(listings):
        for key in _entity_keys(listing):
            if key in key_to_index:
                _union(parent, index, key_to_index[key])
            else:
                key_to_index[key] = index

    groups: dict[int, list[ProviderListingInstance]] = defaultdict(list)
    for index, listing in enumerate(listings):
        groups[_find(parent, index)].append(listing)

    records = [_canonical_entity_from_group(group) for group in groups.values()]
    return pd.DataFrame([record.model_dump() for record in records]).sort_values("provider_entity_id").reset_index(drop=True)


def normalize_business_name(name: str) -> str:
    """Normalize business names for exact deterministic entity keys."""
    text = re.sub(r"[^0-9a-z]+", " ", str(name).lower())
    tokens = [token for token in text.split() if token not in BUSINESS_SUFFIX_NOISE]
    return " ".join(tokens).strip()


def normalize_website_domain(url: str | None) -> str | None:
    """Normalize URL/domain to a bare domain without protocol, path, or www."""
    if url is None or not str(url).strip():
        return None
    text = str(url).strip().lower()
    parsed = urlparse(text if "://" in text else f"https://{text}")
    domain = parsed.netloc or parsed.path.split("/")[0]
    domain = domain.split("@")[-1].split(":")[0]
    if domain.startswith("www."):
        domain = domain[4:]
    return domain or None


def normalize_phone(phone: str | None) -> str | None:
    """Normalize phone numbers to digits only when at least seven digits exist."""
    if phone is None:
        return None
    digits = re.sub(r"\D+", "", str(phone))
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    return digits if len(digits) >= 7 else None


def normalize_address_key(address: str | None, city: str | None, state: str | None, zip_code: str | None) -> str | None:
    """Normalize an address/city/state/ZIP tuple for exact matching."""
    normalized_address = normalize_address_text(address)
    if not normalized_address:
        return None
    parts = [
        normalized_address,
        str(city or "").strip().lower(),
        str(state or "").strip().upper(),
        str(zip_code or "").strip(),
    ]
    return "|".join(parts)


def generate_provider_entity_id(row_or_group: Any) -> str:
    """Generate a stable provider entity id from canonical identity fields."""
    if isinstance(row_or_group, list):
        seed = "|".join(sorted(_listing_identity_seed(row) for row in row_or_group))
    elif hasattr(row_or_group, "model_dump"):
        seed = _listing_identity_seed(row_or_group)
    elif isinstance(row_or_group, pd.Series):
        seed = "|".join(str(value) for value in row_or_group.to_dict().values())
    else:
        seed = str(row_or_group)
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]
    return f"provider_{digest}"


def _validated_listing(row: dict[str, Any]) -> ProviderListingInstance:
    payload = row.copy()
    if "coordinate_precision" not in payload or pd.isna(payload.get("coordinate_precision")):
        payload["coordinate_precision"] = "unknown"
    if "location_role" not in payload or pd.isna(payload.get("location_role")):
        payload["location_role"] = "unknown"
    if "location_confidence" not in payload or pd.isna(payload.get("location_confidence")):
        payload["location_confidence"] = "unknown"
    return ProviderListingInstance(**payload)


def _entity_keys(listing: ProviderListingInstance) -> list[tuple[str, str]]:
    name = normalize_business_name(listing.business_display_name)
    website = normalize_website_domain(listing.website)
    phone = normalize_phone(listing.phone)
    address = normalize_address_key(
        listing.public_contact_address_raw,
        listing.public_contact_city,
        listing.public_contact_state,
        listing.public_contact_zip,
    )
    categories = ",".join(sorted(listing.service_categories))
    metro = str(listing.search_area_state or "").lower()
    keys = []
    if website:
        keys.append(("website_name", f"{website}|{name}"))
    if phone:
        keys.append(("phone_name", f"{phone}|{name}"))
    if address:
        keys.append(("address_name", f"{address}|{name}"))
    if name and categories and metro:
        keys.append(("name_category_metro", f"{name}|{categories}|{metro}"))
    return keys


def _canonical_entity_from_group(group: list[ProviderListingInstance]) -> CanonicalProviderEntity:
    first = group[0]
    all_categories = sorted({category for listing in group for category in listing.service_categories})
    observed_search_areas = sorted({area for listing in group if listing.search_area for area in [listing.search_area]})
    observed_platforms = sorted({listing.source_platform for listing in group})
    listing_ids = [listing.listing_id for listing in group if listing.listing_id]
    flags = sorted({flag for listing in group for flag in listing.flags})
    if len(observed_search_areas) > 1:
        flags.append("cross_city_listing")
    address = _first_present([listing.public_contact_address_raw for listing in group])
    city = _first_present([listing.public_contact_city for listing in group])
    state = _first_present([listing.public_contact_state for listing in group])
    zip_code = _first_present([listing.public_contact_zip for listing in group])
    website_domain = _first_present([normalize_website_domain(listing.website) for listing in group])
    primary_phone = _first_present([normalize_phone(listing.phone) for listing in group])
    precision = _select_coordinate_precision([listing.coordinate_precision for listing in group])
    latitude = _first_present([listing.latitude for listing in group])
    longitude = _first_present([listing.longitude for listing in group])

    provisional = {
        "public_contact_address_raw": address,
        "canonical_city": city,
        "canonical_zip": zip_code,
        "observed_search_areas": observed_search_areas,
        "coordinate_precision": precision,
        "flags": flags,
    }
    flags = sorted(set([*flags, *derive_location_flags(provisional)]))

    return CanonicalProviderEntity(
        provider_entity_id=generate_provider_entity_id(group),
        canonical_display_name=first.business_display_name,
        legal_entity_name=None,
        normalized_business_name=normalize_business_name(first.business_display_name),
        website_domain=website_domain,
        primary_phone=primary_phone,
        public_contact_address_raw=address,
        registry_principal_address_raw=None,
        operating_address_raw=None,
        canonical_city=city,
        canonical_state=state,
        canonical_zip=zip_code,
        service_categories=all_categories,
        observed_search_areas=observed_search_areas,
        observed_source_platforms=observed_platforms,
        listing_instance_count=len(group),
        location_role=first.location_role,
        location_confidence=first.location_confidence,
        coordinate_precision=precision,
        latitude=latitude,
        longitude=longitude,
        flags=flags,
        evidence_listing_ids=listing_ids,
        entity_resolution_notes="Deterministic exact-key entity resolution; no fuzzy matching.",
    )


def _listing_identity_seed(listing: ProviderListingInstance) -> str:
    name = normalize_business_name(listing.business_display_name)
    return "|".join(
        part or ""
        for part in (
            normalize_website_domain(listing.website),
            normalize_phone(listing.phone),
            normalize_address_key(listing.public_contact_address_raw, listing.public_contact_city, listing.public_contact_state, listing.public_contact_zip),
            name,
        )
    )


def _find(parent: list[int], index: int) -> int:
    while parent[index] != index:
        parent[index] = parent[parent[index]]
        index = parent[index]
    return index


def _union(parent: list[int], left: int, right: int) -> None:
    left_root = _find(parent, left)
    right_root = _find(parent, right)
    if left_root != right_root:
        parent[right_root] = left_root


def _first_present(values: list[Any]) -> Any:
    for value in values:
        if value is not None and not pd.isna(value) and str(value).strip():
            return value
    return None


def _select_coordinate_precision(values: list[str]) -> str:
    order = ["rooftop", "parcel", "street", "zip_centroid", "city_centroid", "unknown"]
    observed = {str(value).strip().lower() for value in values if str(value).strip()}
    for precision in order:
        if precision in observed:
            return precision
    return "unknown"
