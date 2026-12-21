# hotdocs-criterion: sha256:a8527abd765bef605c5c0ec30da55d0173843824a0352164bdd7110a6a808ca3
"""AC-DIFF-001: a renamed entity matches its renamed_from catalog table.

Given a manifest with entities core.customer (renamed_from client) and
core.orders, and a catalog with core.client and nothing else, using the
duckdb-like fake dialect whose hooks are identities, diff yields
rename_table for core.customer with detail {"from": "client", "to":
"customer"} and create_table for core.orders, and no column changes for
customer when its columns equal client's.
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


def _column(name, type_text, nullable, physical=None):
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
        "meta": {} if physical is None else {"physical_type": physical},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, schema, columns,
          renamed_from=None, original_file_path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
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
        "original_file_path": original_file_path,
    }


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def _fake_dialect(dc):
    class FakeDuckDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self):
            super().__init__(quoting=False)
            self.name = "duckdb"
            self.variant = None
            caps = self.capabilities
            try:
                caps.dialect = "duckdb"
            except Exception:
                pass

        def quote_identifier(self, name):
            return name

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def render_type(self, type_text):
            return type_text

        def normalize_default(self, raw):
            return raw

        def render_default(self, text):
            return text

        def string_literal(self, value):
            return value

    return FakeDuckDialect()


def test_ac_diff_001_rename_and_create():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    customer_cols = [
        _column("id", "bigint", False),
        _column("name", "string", True),
    ]
    client_cols = [
        _column("id", "bigint", False, physical="bigint"),
        _column("name", "string", True, physical="string"),
    ]
    orders_cols = [
        _column("order_id", "bigint", False),
        _column("amount", "decimal(10,2)", True),
    ]

    manifest = _manifest(mt, "shop", [
        _node("entity.shop.customer", "entity", "shop", "customer", "core",
              customer_cols, renamed_from="client",
              original_file_path="models/customer.yml"),
        _node("entity.shop.orders", "entity", "shop", "orders", "core",
              orders_cols, original_file_path="models/orders.yml"),
    ])
    catalog = _manifest(mt, None, [
        _node("table.core.client", "table", None, "client", "core",
              client_cols),
    ])

    dialect = _fake_dialect(dc)
    modes = {"entity.shop.customer": {}, "entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = [
        (field(c, "kind"), field(c, "unique_id"), field(c, "relation_key"))
        for c in changes
    ]

    renames = [c for c in changes if field(c, "kind") == "rename_table"]
    assert len(renames) == 1, summary
    rename = renames[0]
    assert field(rename, "unique_id") == "entity.shop.customer", summary
    assert field(rename, "relation_key") == "core.customer", summary
    assert field(rename, "classification") == "safe"
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}

    creates = [c for c in changes if field(c, "kind") == "create_table"]
    assert len(creates) == 1, summary
    create = creates[0]
    assert field(create, "unique_id") == "entity.shop.orders", summary
    assert field(create, "relation_key") == "core.orders", summary
    assert field(create, "classification") == "additive"
    assert dict(field(create, "detail")) == {}

    # No column (or any other) changes for customer beyond the rename.
    customer_other = [
        c for c in changes
        if field(c, "unique_id") == "entity.shop.customer"
        and field(c, "kind") != "rename_table"
    ]
    assert customer_other == [], summary

    # Exactly these two changes: nothing for orders beyond create_table,
    # and the matched client table is not dropped.
    assert sorted((k, u) for k, u, _ in summary) == [
        ("create_table", "entity.shop.orders"),
        ("rename_table", "entity.shop.customer"),
    ], summary