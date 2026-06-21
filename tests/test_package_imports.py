"""Import-smoke tests: every module in the package imports cleanly.

Guards against dead modules that import removed subpackages (the failure mode
that left ``models/baseline_estimators.py`` un-importable after the geo/pricing
layer was stripped).
"""
import importlib
import pkgutil

import realbooks_cost_model as pkg


def test_all_package_modules_import_cleanly():
    failures: dict[str, str] = {}
    for module in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
        try:
            importlib.import_module(module.name)
        except Exception as exc:  # noqa: BLE001 - we want to report any import error
            failures[module.name] = repr(exc)
    assert not failures, f"modules failed to import: {failures}"


def test_key_public_modules_are_importable():
    for name in [
        "realbooks_cost_model.data.schema",
        "realbooks_cost_model.features.build_features",
        "realbooks_cost_model.regions.static_regions",
        "realbooks_cost_model.models.baseline",
        "realbooks_cost_model.pipelines.build_training_dataset",
        "realbooks_cost_model.external.cost_to_renovate",
        "realbooks_cost_model.external.labor_index",
        "realbooks_cost_model.external.zhvi",
        "realbooks_cost_model.external.manifest",
        "realbooks_cost_model.experiments.external_feature_ablation",
    ]:
        assert importlib.import_module(name) is not None
