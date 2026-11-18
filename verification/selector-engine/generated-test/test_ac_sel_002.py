# hotdocs-criterion: sha256:318598bde579e4bc98bcad92da2a6ccb66f0cc9ba932b4f743d164efa5e0e734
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


def _gen_dir():
    for p in Path(selector_engine.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _load_manifest_types():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    if flat.is_file():
        return load_module(str(flat), "manifest_types")
    if pkg.is_file():
        return load_module(str(pkg), "manifest_types")
    return None


CUSTOMER = "entity.shop.customer"
DIM_DATE = "entity.dims.dim_date"
REGIONS = "source.shop.erp.regions"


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


def _manifest_dict():
    return {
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
        "nodes": {
            CUSTOMER: _node(CUSTOMER, "entity", "shop", "customer", "core",
                            None, "sales", ["Finance"],
                            "models/sales/customer.yml"),
            DIM_DATE: _node(DIM_DATE, "entity", "dims", "dim_date", "marts",
                            None, None, [], "models/date.yml"),
            REGIONS: _node(REGIONS, "source", "shop", "regions", "raw",
                           "erp", None, [], "models/sources.yml"),
        },
    }


@pytest.fixture(scope="module")
def manifest():
    mt = _load_manifest_types()
    d = _manifest_dict()
    if mt is not None and hasattr(mt, "manifest_from_dict"):
        return mt.manifest_from_dict(d)
    return d


@pytest.fixture(scope="module")
def repo_root():
    gen = _gen_dir()
    return str(gen.parent) if gen is not None else None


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


@pytest.mark.parametrize("selection,expected", CASES,
                         ids=[c[0][0] for c in CASES])
def test_selector_methods_match(manifest, repo_root, selection, expected):
    if repo_root is not None:
        result = selector_engine.select(manifest, selection,
                                        repo_root=repo_root)
    else:
        result = selector_engine.select(manifest, selection)
    assert list(result) == expected