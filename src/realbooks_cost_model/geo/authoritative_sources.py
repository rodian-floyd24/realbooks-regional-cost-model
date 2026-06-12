from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


DEFAULT_SOURCE_NAME = "Documented K5 ZIP crosswalk seed based on HUD-USPS/Census geography fields"
DEFAULT_SOURCE_VINTAGE = "2026-06-04"
ZCTA_CAVEAT = (
    "ZCTAs are approximate Census representations of ZIP service areas and are "
    "not official USPS delivery boundaries."
)


@dataclass(frozen=True)
class GeographySource:
    """Metadata for an external or documented geography source."""

    source_name: str
    source_vintage: str
    source_file: str
    notes: str

    def to_dict(self) -> dict[str, str]:
        """Return a JSON-serializable source metadata dictionary."""
        return {
            "source_name": self.source_name,
            "source_vintage": self.source_vintage,
            "source_file": self.source_file,
            "notes": self.notes,
        }


def documented_k5_crosswalk_source(source_file: str | Path = "built_in_k5_subset") -> GeographySource:
    """Return metadata for the built-in documented K5 ZIP crosswalk subset."""
    return GeographySource(
        source_name=DEFAULT_SOURCE_NAME,
        source_vintage=DEFAULT_SOURCE_VINTAGE,
        source_file=str(source_file),
        notes=(
            "Small K5 ZIP subset structured like a HUD-USPS ZIP-county/CBSA "
            "crosswalk. Replace or augment with official HUD-USPS/Census files "
            f"for broader coverage. {ZCTA_CAVEAT}"
        ),
    )
