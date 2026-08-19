from __future__ import annotations

import json
import importlib.util
from pathlib import Path
import sys

import pandas as pd

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts/build_construction_price_medians.py"
SPEC = importlib.util.spec_from_file_location("build_construction_price_medians", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
builder = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = builder
SPEC.loader.exec_module(builder)


def _observation(role: str, cost: float) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "scope_id": "scope-a",
                "construction_subcategory": "system-a",
                "job_type": "replacement",
                "normalized_unit_cost": cost,
                "source_role": role,
                "mapping_confidence": 1.0,
                "maximum_specificity": "exact_scope_subcategory_job",
            }
        ]
    )


def test_default_median_builder_excludes_synthetic_even_when_file_exists(
    tmp_path: Path, monkeypatch,
) -> None:
    paths = {
        name: tmp_path / f"{name}.csv"
        for name in ("historical", "synthetic", "external", "operational")
    }
    for path in paths.values():
        path.write_text("placeholder\n", encoding="utf-8")

    monkeypatch.setattr(builder, "_catalog_observations", lambda: _observation("static_catalog_prior", 10))
    monkeypatch.setattr(builder, "_historical_observations", lambda _: _observation("observed_transaction", 12))
    monkeypatch.setattr(builder, "_standardized_external_observations", lambda _: pd.DataFrame())
    monkeypatch.setattr(builder, "_operational_outcome_observations", lambda _: pd.DataFrame())
    monkeypatch.setattr(builder, "_synthetic_observations", lambda _: _observation("synthetic_prior", 999))

    production = builder.build_all_source_medians(
        paths["historical"],
        paths["synthetic"],
        paths["external"],
        paths["operational"],
    )
    production_composition = [
        json.loads(value) for value in production["source_composition"]
    ]
    assert all("synthetic_prior" not in value for value in production_composition)

    research = builder.build_all_source_medians(
        paths["historical"],
        paths["synthetic"],
        paths["external"],
        paths["operational"],
        include_synthetic_research=True,
    )
    research_composition = [json.loads(value) for value in research["source_composition"]]
    assert any("synthetic_prior" in value for value in research_composition)
