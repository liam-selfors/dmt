# hotdocs-criterion: sha256:34b86b48720250a90a74ebf4d70943920e619d3b87dff6fa970ed11469386b49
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
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable, catalog=False):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": type_text} if catalog else {},
        "renamed_from": None,
    }


def _entity(name, columns, renamed_from=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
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
        "grants": [],
        "renamed_from": renamed_from,
        "original_file_path": "models/" + name + ".yml",
    }


def _table(name, columns):
    return {
        "unique_id": "table.core." + name,
        "resource_type": "table",
        "package": None,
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
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _make_dialect(dialect_core):
    Base = dialect_core.BaseDialect

    class FakeDuckDialect(Base):
        name = "duckdb"
        variant = None

        def quote_identifier(self, name):
            return name

        def render_type(self, type_text):
            return type_text

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def render_default(self, text):
            return text

        def normalize_default(self, raw):
            return raw

    d = FakeDuckDialect(quoting=False)
    d.name = "duckdb"
    d.variant = None
    return d


def test_ac_diff_001_rename_table_via_renamed_from_and_create_unmatched():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    customer_cols = [
        _column("customer_id", "bigint", False),
        _column("customer_name", "string", True),
    ]
    client_cols = [
        _column("customer_id", "bigint", False, catalog=True),
        _column("customer_name", "string", True, catalog=True),
    ]
    orders_cols = [
        _column("order_id", "bigint", False),
        _column("amount", "decimal(10,2)", True),
    ]

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _entity("customer", customer_cols, renamed_from="client"),
            "entity.shop.orders": _entity("orders", orders_cols),
        },
    }
    catalog_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.client": _table("client", client_cols),
        },
    }
    manifest = manifest_types.manifest_from_dict(manifest_dict)
    catalog = manifest_types.manifest_from_dict(catalog_dict)

    dialect = _make_dialect(dialect_core)
    modes = {"entity.shop.customer": {}, "entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = [(field(c, "kind"), field(c, "unique_id")) for c in changes]

    renames = [c for c in changes if field(c, "kind") == "rename_table"]
    assert len(renames) == 1, summary
    rename = renames[0]
    assert field(rename, "unique_id") == "entity.shop.customer", summary
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}
    assert field(rename, "classification") == "safe"

    creates = [c for c in changes if field(c, "kind") == "create_table"]
    assert len(creates) == 1, summary
    create = creates[0]
    assert field(create, "unique_id") == "entity.shop.orders", summary
    assert field(create, "relation_key") == "core.orders"
    assert field(create, "classification") == "additive"
    assert dict(field(create, "detail")) == {}

    # No column (or any other) changes for customer, whose columns equal client's.
    customer_changes = [
        c for c in changes
        if field(c, "unique_id") == "entity.shop.customer"
        and field(c, "kind") != "rename_table"
    ]
    assert customer_changes == [], summary
    column_kinds = {
        "add_column", "drop_column", "rename_column", "alter_column_type",
        "alter_column_nullable", "alter_column_default", "alter_column_comment",
    }
    assert not [c for c in changes if field(c, "kind") in column_kinds], summary

    # The changes are exactly these two.
    assert sorted(summary) == sorted([
        ("rename_table", "entity.shop.customer"),
        ("create_table", "entity.shop.orders"),
    ])