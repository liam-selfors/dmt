# hotdocs-criterion: sha256:fe2db64b675bd107e92e323b1e62979b8d27c0b62b1b4bbc217ebda4e2bd5613
import copy
import importlib.util
import sys
from pathlib import Path

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def dc():
    import dialect_core
    return dialect_core


_MT = []
_PG = []


def _find_manifest_types_path():
    starts = []
    f = getattr(dc(), "__file__", None)
    if f:
        starts.append(Path(f).resolve())
    starts.append(Path.cwd().resolve() / "x")
    starts.append(Path(__file__).resolve())
    for start in starts:
        for parent in start.parents:
            gens = ([parent] if parent.name == "gen" else []) + [parent / "gen"]
            for gen in gens:
                base = gen / "manifest-types"
                flat = base / "manifest_types.py"
                if flat.is_file():
                    return flat
                pkg = base / "manifest_types" / "__init__.py"
                if pkg.is_file():
                    return pkg
    return None


def mt():
    if _MT:
        return _MT[0]
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        _MT.append(existing)
        return existing
    path = _find_manifest_types_path()
    if path is None:
        pytest.fail("manifest-types module not found")
    module = load_module(str(path), "manifest_types")
    _MT.append(module)
    return module


def Pg():
    if not _PG:
        base = dc().BaseDialect

        def fold_identifier(self, name):
            return name.lower()

        cls = type("Pg", (base,), {"fold_identifier": fold_identifier})
        _PG.append(cls)
    return _PG[0]()


def col(name):
    return {
        "name": name, "type": "bigint", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def node(unique_id, resource_type, name, columns, indexes=None, package="shop"):
    return {
        "unique_id": unique_id, "resource_type": resource_type,
        "package": package, "name": name, "database": None, "schema": "shop",
        "source_name": None, "description": "", "subject_area": None,
        "tags": [], "owner": None, "meta": {},
        "columns": [col(c) for c in columns], "primary_key": None,
        "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [
            {"name": n, "columns": list(cs), "unique": False}
            for n, cs in (indexes or [])
        ],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None if resource_type == "table" else "models/shop.yml",
    }


def manifest(nodes, project_name="shop"):
    m = mt()
    return m.manifest_from_dict({
        "metadata": m.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def catalog(nodes):
    return manifest(nodes, project_name=None)


def cat_table(name, columns, indexes=None):
    return node("table.shop." + name, "table", name, columns, indexes, package=None)


def names(cols):
    return [field(c, "name") for c in cols]


def test_align_names_respells_copy_and_stored_names():
    cat = catalog([
        cat_table("Customer", ["id", "Email"], [("Ix_Email", ["Email"])]),
        cat_table("orders", ["id"]),
    ])
    desired = manifest([
        node("entity.shop.customer", "entity", "Customer",
             ["id", "email", "Phone"], [("ix_email", ["email"])]),
        node("entity.shop.orders", "entity", "Orders", ["id", "Email"]),
    ])
    snapshot = copy.deepcopy(desired)
    dialect = Pg()
    plain = Pg()

    result = dc().align_names(desired, cat, dialect)
    new_manifest, new_dialect = result

    nodes = field(new_manifest, "nodes")
    customer = nodes["entity.shop.customer"]
    orders = nodes["entity.shop.orders"]
    assert field(customer, "name") == "Customer"
    assert field(orders, "name") == "orders"
    assert names(field(customer, "columns")) == ["id", "Email", "Phone"]
    idx = field(customer, "indexes")
    assert len(idx) == 1
    assert field(idx[0], "name") == "Ix_Email"
    assert list(field(idx[0], "columns")) == ["Email"]
    assert names(field(orders, "columns")) == ["id", "email"]

    # the given manifest is unchanged
    assert desired == snapshot
    assert new_manifest is not desired

    # the returned dialect quotes exactly the stored names
    for n in ["Customer", "Email", "Ix_Email"]:
        assert new_dialect.quote_identifier(n) == '"' + n + '"'
    for n in ["id", "email", "Phone", "orders", "Orders", "customer",
              "shop", "ix_email", "EMAIL", "CUSTOMER", "IX_EMAIL"]:
        assert new_dialect.quote_identifier(n) == plain.quote_identifier(n)


def test_align_names_returns_given_objects_when_nothing_folds_differently():
    cat = catalog([
        cat_table("customer", ["id", "email"], [("ix_email", ["email"])]),
        cat_table("orders", ["id"]),
    ])
    desired = manifest([
        node("entity.shop.customer", "entity", "Customer",
             ["id", "email", "Phone"], [("ix_email", ["email"])]),
        node("entity.shop.orders", "entity", "Orders", ["id", "Email"]),
    ])
    dialect = Pg()
    new_manifest, new_dialect = dc().align_names(desired, cat, dialect)
    assert new_manifest is desired
    assert new_dialect is dialect


def test_align_names_exact_match_wins_and_ambiguous_raises():
    cat = catalog([cat_table("Customer", ["id", "Email", "EMAIL"])])

    keep = manifest([node("entity.shop.customer", "entity", "Customer", ["id", "EMAIL"])])
    new_manifest, _ = dc().align_names(keep, cat, Pg())
    customer = field(new_manifest, "nodes")["entity.shop.customer"]
    assert names(field(customer, "columns")) == ["id", "EMAIL"]

    ambiguous = manifest([node("entity.shop.customer", "entity", "Customer", ["id", "email"])])
    with pytest.raises(ValueError) as excinfo:
        dc().align_names(ambiguous, cat, Pg())
    message = str(excinfo.value)
    assert "Email" in message
    assert "EMAIL" in message