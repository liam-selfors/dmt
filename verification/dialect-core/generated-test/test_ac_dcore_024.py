# hotdocs-criterion: sha256:6695bf7930e30070788f2b3bdf3e8991aa0a051868fd8d8cb7433e8fa439420f
"""AC-DCORE-024: align_names respells a manifest to the catalog's stored names."""

import importlib.util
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


def _candidate_gen_dirs():
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


_MT = []


def _manifest_types():
    if _MT:
        return _MT[0]
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "manifest_from_dict"):
        _MT.append(existing)
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            mod = load_module(str(path), "manifest_types")
            _MT.append(mod)
            return mod
    pytest.fail("manifest-types module not found")


_PG = []


def Pg():
    if not _PG:
        base = getattr(dialect_core, "BaseDialect")

        class _Pg(base):
            def fold_identifier(self, name):
                return name.lower()

        _PG.append(_Pg)
    return _PG[0]()


def column(name):
    return {
        "name": name, "type": "bigint", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def index(name, columns):
    return {"name": name, "columns": list(columns), "unique": False}


def node(unique_id, resource_type, name, schema, columns, indexes=(), path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": "shop",
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [column(c) for c in columns], "primary_key": None,
        "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [index(n, cols) for n, cols in indexes], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": path,
    }


def manifest(nodes, project_name):
    mt = _manifest_types()
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def desired_manifest(customer_columns=("id", "email", "Phone"),
                     customer_indexes=(("ix_email", ["email"]),),
                     with_orders=True):
    nodes = [node("entity.shop.Customer", "entity", "Customer", "shop",
                  customer_columns, customer_indexes, "models/shop.yml")]
    if with_orders:
        nodes.append(node("entity.shop.Orders", "entity", "Orders", "shop",
                          ["id", "Email"], (), "models/shop.yml"))
    return manifest(nodes, "shop")


def catalog_manifest(tables):
    return manifest(tables, None)


def find_node(m, name_ci):
    hits = [n for n in field(m, "nodes").values()
            if field(n, "name").lower() == name_ci.lower()]
    assert len(hits) == 1, hits
    return hits[0]


def column_names(n):
    return [field(c, "name") for c in field(n, "columns")]


def test_align_names_respells_to_catalog_spelling():
    mt = _manifest_types()
    desired = desired_manifest()
    catalog = catalog_manifest([
        node("table.shop.Customer", "table", "Customer", "shop", ["id", "Email"],
             (("Ix_Email", ["Email"]),)),
        node("table.shop.orders", "table", "orders", "shop", ["id"]),
    ])
    before = mt.manifest_to_dict(desired)
    dialect = Pg()

    new_manifest, new_dialect = dialect_core.align_names(desired, catalog, dialect)

    assert mt.manifest_to_dict(desired) == before

    customer = find_node(new_manifest, "customer")
    orders = find_node(new_manifest, "orders")
    assert field(customer, "name") == "Customer"
    assert field(orders, "name") == "orders"

    assert column_names(customer) == ["id", "Email", "Phone"]
    idx = field(customer, "indexes")
    assert len(idx) == 1
    assert field(idx[0], "name") == "Ix_Email"
    assert list(field(idx[0], "columns")) == ["Email"]

    assert column_names(orders) == ["id", "email"]

    for name in ("Customer", "Email", "Ix_Email"):
        assert dialect.quote_identifier(name) == name
        assert new_dialect.quote_identifier(name) == '"' + name + '"'
    for name in ("orders", "Orders", "email", "Phone", "id", "shop",
                 "customer", "ix_email", "EMAIL"):
        assert new_dialect.quote_identifier(name) == dialect.quote_identifier(name)


def test_align_names_returns_same_objects_when_nothing_folds_differently():
    desired = desired_manifest()
    catalog = catalog_manifest([
        node("table.shop.customer", "table", "customer", "shop", ["id", "email"],
             (("ix_email", ["email"]),)),
        node("table.shop.orders", "table", "orders", "shop", ["id"]),
    ])
    dialect = Pg()
    new_manifest, new_dialect = dialect_core.align_names(desired, catalog, dialect)
    assert new_manifest is desired
    assert new_dialect is dialect


def _clash_catalog():
    return catalog_manifest([
        node("table.shop.Customer", "table", "Customer", "shop",
             ["id", "Email", "EMAIL"]),
    ])


def test_exact_spelling_wins_among_case_distinct_columns():
    desired = desired_manifest(customer_columns=("id", "EMAIL"),
                               customer_indexes=(), with_orders=False)
    new_manifest, _ = dialect_core.align_names(desired, _clash_catalog(), Pg())
    customer = find_node(new_manifest, "customer")
    assert column_names(customer) == ["id", "EMAIL"]


def test_ambiguous_case_insensitive_match_raises():
    desired = desired_manifest(customer_columns=("id", "email"),
                               customer_indexes=(), with_orders=False)
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(desired, _clash_catalog(), Pg())
    message = str(excinfo.value)
    assert "Email" in message
    assert "EMAIL" in message