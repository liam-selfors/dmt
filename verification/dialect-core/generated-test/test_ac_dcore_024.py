# hotdocs-criterion: sha256:df528f731e710aaa59b2f2ef6a37395ce8c85c07e84795476f6ded2d980ebf39
import copy
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_paths():
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    seen = set()
    for start in starts:
        for parent in [start] + list(start.parents):
            for gen in ([parent] if parent.name == "gen" else []) + [parent / "gen"]:
                base = gen / "manifest-types"
                for path in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
                    key = str(path)
                    if key in seen:
                        continue
                    seen.add(key)
                    if path.is_file():
                        yield path


_MT = []


def MT():
    if _MT:
        return _MT[0]
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        _MT.append(existing)
        return existing
    for value in vars(dialect_core).values():
        if hasattr(value, "manifest_from_dict") and hasattr(value, "Manifest"):
            _MT.append(value)
            return value
    for path in _candidate_paths():
        module = load_module(str(path), "manifest_types")
        _MT.append(module)
        return module
    raise RuntimeError("manifest-types not found")


def make_pg():
    class Pg(dialect_core.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    return Pg


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.0.0",
    "generated_at": "2026-01-01T00:00:00Z",
    "invocation_id": "test-invocation",
}


def column(name):
    return {
        "name": name, "type": "bigint", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def node(unique_id, resource_type, package, name, columns, indexes=(), file_path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "shop", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [column(c) for c in columns], "primary_key": None,
        "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [
            {"name": iname, "columns": list(icols), "unique": False}
            for iname, icols in indexes
        ],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": file_path,
    }


def manifest(project_name, nodes):
    return MT().manifest_from_dict({
        "metadata": dict(METADATA),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def catalog_table(name, columns, indexes=()):
    return node("table.shop." + name, "table", None, name, columns, indexes)


def entity(name, columns, indexes=()):
    return node("entity.shop." + name, "entity", "shop", name, columns, indexes,
                "models/" + name.lower() + ".yml")


def find_node(m, lower_name):
    found = [n for n in field(m, "nodes").values() if field(n, "name").lower() == lower_name]
    assert len(found) == 1, found
    return found[0]


def column_names(n):
    return [field(c, "name") for c in field(n, "columns")]


def test_align_names_respells_copy_and_quotes_stored_names():
    Pg = make_pg()
    catalog = manifest(None, [
        catalog_table("Customer", ["id", "Email"], [("Ix_Email", ["Email"])]),
        catalog_table("orders", ["id"]),
    ])
    desired = manifest("shop", [
        entity("Customer", ["id", "email", "Phone"], [("ix_email", ["email"])]),
        entity("Orders", ["id", "Email"]),
    ])
    snapshot = copy.deepcopy(desired)
    dialect = Pg()

    result = dialect_core.align_names(desired, catalog, dialect)
    new_manifest, new_dialect = result

    names = sorted(field(n, "name") for n in field(new_manifest, "nodes").values())
    assert names == sorted(["Customer", "orders"])

    customer = find_node(new_manifest, "customer")
    assert field(customer, "name") == "Customer"
    assert column_names(customer) == ["id", "Email", "Phone"]
    indexes = field(customer, "indexes")
    assert len(indexes) == 1
    assert field(indexes[0], "name") == "Ix_Email"
    assert list(field(indexes[0], "columns")) == ["Email"]

    orders = find_node(new_manifest, "orders")
    assert field(orders, "name") == "orders"
    assert column_names(orders) == ["id", "email"]

    # the given manifest is unchanged
    assert desired == snapshot
    assert field(find_node(desired, "customer"), "name") == "Customer"
    assert column_names(find_node(desired, "customer")) == ["id", "email", "Phone"]
    assert field(find_node(desired, "orders"), "name") == "Orders"
    assert column_names(find_node(desired, "orders")) == ["id", "Email"]
    assert field(field(find_node(desired, "customer"), "indexes")[0], "name") == "ix_email"

    # the returned dialect quotes the stored names
    for name in ["Customer", "Email", "Ix_Email"]:
        assert new_dialect.quote_identifier(name) == '"' + name + '"'

    # and nothing else that was not quoted before
    base = Pg()
    for name in ["id", "orders", "Orders", "shop", "email", "Phone", "phone",
                 "ix_email", "customer", "CUSTOMER", "EMAIL", "ix_EMAIL"]:
        before = base.quote_identifier(name)
        after = new_dialect.quote_identifier(name)
        if before == name:
            assert after == name, name


def test_align_names_returns_given_objects_when_nothing_folds_differently():
    Pg = make_pg()
    catalog = manifest(None, [
        catalog_table("customer", ["id", "email"], [("ix_email", ["email"])]),
        catalog_table("orders", ["id"]),
    ])
    desired = manifest("shop", [
        entity("Customer", ["id", "email", "Phone"], [("ix_email", ["email"])]),
        entity("Orders", ["id", "Email"]),
    ])
    dialect = Pg()

    new_manifest, new_dialect = dialect_core.align_names(desired, catalog, dialect)

    assert new_manifest is desired
    assert new_dialect is dialect


def test_align_names_exact_match_wins_and_ambiguous_match_raises():
    Pg = make_pg()
    catalog = manifest(None, [
        catalog_table("Customer", ["Email", "EMAIL"]),
    ])

    exact = manifest("shop", [entity("Customer", ["EMAIL"])])
    new_manifest, _ = dialect_core.align_names(exact, catalog, Pg())
    customer = find_node(new_manifest, "customer")
    assert column_names(customer) == ["EMAIL"]

    ambiguous = manifest("shop", [entity("Customer", ["email"])])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(ambiguous, catalog, Pg())
    message = str(excinfo.value)
    assert "Email" in message
    assert "EMAIL" in message