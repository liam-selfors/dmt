# hotdocs-criterion: sha256:2b6d31d3a6220f69c1e3b67df8a05434eaa5f6cb0f48bce7a7f7a09b3ac29b56
"""AC-DIFF-010: grants are compared as (privilege, role) sets against previous.

Given a dialect with grants true, desired grants select to [analyst, auditor],
previous grants select to [analyst, intern], and a new entity with grants
select to [analyst]
When diff is called
Then the existing entity gives grant select auditor and revoke select intern,
and the new entity gives create_table and grant select analyst
"""

import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, grants, columns, path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": grants,
        "renamed_from": None,
        "original_file_path": path,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _grant_pairs(changes, unique_id):
    pairs = set()
    for c in changes:
        if field(c, "unique_id") != unique_id:
            continue
        kind = field(c, "kind")
        if kind in ("grant", "revoke"):
            detail = field(c, "detail")
            pairs.add(
                (
                    kind,
                    str(field(detail, "privilege")).lower(),
                    str(field(detail, "role")),
                )
            )
    return pairs


def test_ac_diff_010_grants_compared_as_sets_against_previous():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "grants") is True

    orders_id = "entity.shop.orders"
    customers_id = "entity.shop.customers"

    desired = _manifest(
        mt,
        "shop",
        [
            _node(
                orders_id,
                "entity",
                "shop",
                "orders",
                [{"privilege": "select", "to": ["analyst", "auditor"]}],
                [_column("id", "integer")],
                "models/orders.yml",
            ),
            _node(
                customers_id,
                "entity",
                "shop",
                "customers",
                [{"privilege": "select", "to": ["analyst"]}],
                [_column("id", "integer")],
                "models/customers.yml",
            ),
        ],
    )

    previous = _manifest(
        mt,
        "shop",
        [
            _node(
                orders_id,
                "entity",
                "shop",
                "orders",
                [{"privilege": "select", "to": ["analyst", "intern"]}],
                [_column("id", "integer")],
                "models/orders.yml",
            ),
        ],
    )

    catalog = _manifest(
        mt,
        None,
        [
            _node(
                "table.core.orders",
                "table",
                None,
                "orders",
                [],
                [_column("id", "integer", "INTEGER")],
                None,
            ),
        ],
    )

    modes = {orders_id: {}, customers_id: {}}

    result = diff_engine.diff(desired, catalog, dialect, modes, previous=previous)
    changes = list(field(result, "changes"))

    # Existing entity: grant auditor, revoke intern, nothing for analyst.
    assert _grant_pairs(changes, orders_id) == {
        ("grant", "select", "auditor"),
        ("revoke", "select", "intern"),
    }
    assert not any(
        field(c, "unique_id") == orders_id and field(c, "kind") == "create_table"
        for c in changes
    )

    # New entity: create_table plus grant select analyst.
    assert any(
        field(c, "unique_id") == customers_id and field(c, "kind") == "create_table"
        for c in changes
    )
    assert _grant_pairs(changes, customers_id) == {("grant", "select", "analyst")}

    for c in changes:
        if field(c, "kind") in ("grant", "revoke"):
            assert field(c, "classification") == "safe"