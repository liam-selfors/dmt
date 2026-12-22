# hotdocs-criterion: sha256:84ab13ba3f3b5bbdb19e71b3621f4e8367d153daa1f66b6ab3ac56d41de5ef0f
"""AC-DIFF-022 (covers R-DIFF-006).

A desired foreign key matches a catalog foreign key when columns, referenced
relation key and referenced columns are equal case-insensitively. The desired
side's referenced relation key comes from the manifest node its
ref_unique_id names. The catalog side's key is its ref_unique_id without the
leading "table.", even when the catalog does not hold that table.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _module_file(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _start_points():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve().parent)
    except Exception:
        pass
    try:
        starts.append(Path.cwd().resolve())
    except Exception:
        pass
    for entry in sys.path:
        try:
            starts.append(Path(entry or ".").resolve())
        except Exception:
            pass
    return starts


def _find_dependency_file(slug):
    module_name = slug.replace("-", "_")
    seen = set()
    for start in _start_points():
        for p in [start] + list(start.parents):
            key = str(p)
            if key in seen:
                continue
            seen.add(key)
            candidates = []
            if p.name == "gen":
                candidates.append(p / slug)
            candidates.append(p / "gen" / slug)
            for base in candidates:
                found = _module_file(base, module_name)
                if found is not None:
                    return found
    return None


_LOADED = {}


def _dependency(slug):
    if slug in _LOADED:
        return _LOADED[slug]
    module_name = slug.replace("-", "_")
    path = _find_dependency_file(slug)
    if path is None:
        pytest.fail("could not locate dependency " + slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            _LOADED[slug] = existing
            return existing
    module = load_module(str(path), module_name)
    _LOADED[slug] = module
    return module


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _desired_manifest(mt):
    source = mt.Node(
        unique_id="source.shop.raw.customer",
        resource_type="source",
        package="shop",
        name="customer",
        database=None,
        schema="raw",
        source_name="raw",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        original_file_path="models/sources.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[mt.Column(name="customer_id", type="bigint", nullable=False)],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_r",
                columns=["customer_id"],
                ref_unique_id="source.shop.raw.customer",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={source.unique_id: source, orders.unique_id: orders},
    )


def _catalog(mt, ref_unique_id):
    table = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                meta={"physical_type": "BIGINT"},
            )
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_r",
                columns=["CUSTOMER_ID"],
                ref_unique_id=ref_unique_id,
                referenced_columns=["ID"],
            )
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={table.unique_id: table},
    )


def _modes():
    return {"entity.shop.orders": {"fk_orders_r": "native"}}


def _run(ref_unique_id):
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    result = diff_engine.diff(
        _desired_manifest(mt),
        _catalog(mt, ref_unique_id),
        dc.BaseDialect(),
        _modes(),
    )
    return list(field(result, "changes"))


def test_matching_foreign_key_to_uningested_table_produces_no_change():
    changes = _run("table.raw.customer")
    assert changes == [], [
        (field(c, "kind"), field(c, "constraint")) for c in changes
    ]


def test_different_referenced_table_drops_and_adds_foreign_key():
    changes = _run("table.raw.client")
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["add_constraint", "drop_constraint"], [
        (field(c, "kind"), field(c, "constraint")) for c in changes
    ]
    for c in changes:
        assert str(field(c, "constraint")).lower() == "fk_orders_r"