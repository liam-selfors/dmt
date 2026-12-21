# hotdocs-criterion: sha256:63c69e4f6324eee9e83fc8d1e6f44d6a37f8bc575eca601c061fd12f4e38b61e
import importlib.util
import sys
from pathlib import Path

import pytest

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(
        p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _node(unique_id, resource_type, package, name, schema, source_name,
          subject_area, tags, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": subject_area,
        "tags": list(tags),
        "owner": None,
        "meta": {},
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


CUSTOMER = "entity.shop.customer"
DIM_DATE = "entity.dims.dim_date"
REGIONS = "source.shop.erp.regions"


def _manifest():
    mt = _load_manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            CUSTOMER: _node(
                CUSTOMER, "entity", "shop", "customer", "core", None,
                "sales", ["Finance"], "models/sales/customer.yml",
            ),
            DIM_DATE: _node(
                DIM_DATE, "entity", "dims", "dim_date", "marts", None,
                None, [], "models/date.yml",
            ),
            REGIONS: _node(
                REGIONS, "source", "shop", "regions", "raw", "erp",
                None, [], "models/sources.yml",
            ),
        },
    }
    return mt.manifest_from_dict(d)


CASES = [
    (["tag:finance"], [CUSTOMER]),
    (["path:models/sales"], [CUSTOMER]),
    (["path:models/sal"], []),
    (["package:dims"], [DIM_DATE]),
    (["schema:co*"], [CUSTOMER]),
    (["subject_area:sales"], [CUSTOMER]),
    (["source:erp"], [REGIONS]),
    (["source:erp.reg*"], [REGIONS]),
    (["resource_type:source"], [REGIONS]),
    (["shop.cust*"], [CUSTOMER]),
    (["*date*"], [DIM_DATE]),
]


@pytest.mark.parametrize("selection,expected", CASES, ids=[c[0][0] for c in CASES])
def test_ac_sel_002_selector_methods(selection, expected):
    manifest = _manifest()
    result = selector_engine.select(manifest, selection)
    assert list(result) == expected