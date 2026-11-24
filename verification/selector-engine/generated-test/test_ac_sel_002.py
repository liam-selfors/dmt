# hotdocs-criterion: sha256:081a82e4135c40d2f5635216700c1c1717dcbb47ef355f33eff9391e6efeb6ef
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
    return load_module(path, "manifest_types")


def _node(unique_id, resource_type, package, name, schema, path,
          tags=None, subject_area=None, source_name=None):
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
        "tags": list(tags or []),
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
        "original_file_path": path,
    }


CUSTOMER = "entity.shop.customer"
DIM_DATE = "entity.dims.dim_date"
REGIONS = "source.shop.erp.regions"


def _manifest():
    mt = _load_manifest_types()
    nodes = {
        CUSTOMER: _node(
            CUSTOMER, "entity", "shop", "customer", "core",
            "models/sales/customer.yml", tags=["Finance"], subject_area="sales",
        ),
        DIM_DATE: _node(
            DIM_DATE, "entity", "dims", "dim_date", "mart", "models/date.yml",
        ),
        REGIONS: _node(
            REGIONS, "source", "shop", "regions", "raw", "models/sources.yml",
            source_name="erp",
        ),
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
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