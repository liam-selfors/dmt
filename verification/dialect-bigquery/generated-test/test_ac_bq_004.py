# hotdocs-criterion: sha256:8ba3c1080e9d1c03f9669f4f194e64baeb60a9c9e6fb56fa5b847790be2e7e83
import copy
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _node_dict():
    return {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "a",
                "type": "string",
                "nullable": True,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
            {
                "name": "b",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            },
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [
            {"privilege": "select", "to": ["group:analysts@x.com"]},
            {"privilege": "all", "to": ["user:etl@x.com"]},
        ],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }


def _build_node():
    manifest_types = _load_dependency("manifest-types")
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": {
                "dmt_schema_version": 1,
                "dmt_version": "0.1.0",
                "generated_at": "2026-11-16T10:00:00Z",
                "invocation_id": "inv-1",
            },
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "bigquery",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.orders": _node_dict()},
        }
    )
    nodes = field(manifest, "nodes")
    return nodes["entity.shop.orders"]


def _set(value, name, new):
    value = copy.copy(value)
    if isinstance(value, dict):
        value[name] = new
    else:
        setattr(value, name, new)
    return value


def _is_unsupported(exc):
    return isinstance(exc, ValueError) and any(
        cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__
    )


def test_ac_bq_004_bigquery_renderer_overrides():
    node = _build_node()
    columns = list(field(node, "columns"))
    col_a = next(c for c in columns if field(c, "name") == "a")
    col_b = next(c for c in columns if field(c, "name") == "b")

    d = dialect_bigquery.dialect()

    # add_column(b): non-nullable column is unsupported
    with pytest.raises(Exception) as excinfo_b:
        d.add_column(node, col_b)
    assert _is_unsupported(excinfo_b.value), repr(excinfo_b.value)

    # add_column(a)
    assert list(d.add_column(node, col_a)) == [
        "ALTER TABLE core.orders ADD COLUMN a STRING"
    ]

    # alter_column_nullable making a non-nullable is unsupported
    a_not_null = _set(col_a, "nullable", False)
    with pytest.raises(Exception) as excinfo_n:
        d.alter_column_nullable(node, a_not_null)
    assert _is_unsupported(excinfo_n.value), repr(excinfo_n.value)

    # drop_constraint(primary_key)
    assert list(d.drop_constraint(node, "primary_key", "pk_orders")) == [
        "ALTER TABLE core.orders DROP PRIMARY KEY"
    ]

    # comment_column(a with description "x")
    a_described = _set(col_a, "description", "x")
    assert list(d.comment_column(node, a_described)) == [
        "ALTER TABLE core.orders ALTER COLUMN a SET OPTIONS (description='x')"
    ]

    # grant: one statement per grant entry, in declared order
    statements = []
    for g in field(node, "grants"):
        statements.extend(list(d.grant(node, g)))
    assert statements == [
        'GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "group:analysts@x.com"',
        'GRANT `roles/bigquery.dataEditor` ON TABLE core.orders TO "user:etl@x.com"',
    ]