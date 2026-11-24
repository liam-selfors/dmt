# hotdocs-criterion: sha256:57f026ac005804d68bd2ea9c0cd4261d38ef50b59393f625905f9af4033b095d
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import duckdb
import sqlglot

import dialect_duckdb


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


class _Modes(dict):
    """A name -> mode mapping that also exposes ResolvedEnforcement fields."""

    def __init__(self, resolved):
        modes = dict(field(resolved, "modes"))
        super().__init__(modes)
        self.modes = modes
        self.kinds = dict(field(resolved, "kinds"))
        self.errors = list(field(resolved, "errors"))


def _column(name, type_, nullable=True, description=""):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": description, "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _manifest_dict():
    node = {
        "unique_id": "entity.shop.orders", "resource_type": "entity", "package": "shop",
        "name": "orders", "database": None, "schema": "core", "source_name": None,
        "description": "x", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)"),
            _column("note", "string", description="a note"),
        ],
        "primary_key": {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [], "checks": [],
        "indexes": [{"name": "ix_amount", "columns": ["amount"], "unique": False}],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
    return {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.orders": node},
    }


def test_ac_duck_008_full_statement_sequence_parses_and_executes():
    d = dialect_duckdb.dialect()
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    nodes = field(manifest, "nodes")
    o = nodes["entity.shop.orders"]
    d.bind(manifest)

    resolved = dialect_core.resolve_enforcement(o, d.capabilities)
    modes = _Modes(resolved)

    cols = {field(c, "name"): c for c in field(o, "columns")}
    amount = cols["amount"]
    note = cols["note"]

    extra = manifest_types.Column(name="extra", type="string")
    amount_wide = dataclasses.replace(amount, type="decimal(12,2)")
    note_not_null = dataclasses.replace(note, nullable=False)
    amount_default = dataclasses.replace(amount_wide, default="0")
    index = field(o, "indexes")[0]
    renamed = dataclasses.replace(o, name="orders2")

    batches = [
        ("create_schema", lambda: d.create_schema("core")),
        ("create_table", lambda: d.create_table(o, modes, indexes=False)),
        ("add_column", lambda: d.add_column(o, extra)),
        ("rename_column", lambda: d.rename_column(o, "extra", "extra2")),
        ("alter_column_type", lambda: d.alter_column_type(o, amount_wide, old=amount)),
        ("alter_column_nullable", lambda: d.alter_column_nullable(o, note_not_null)),
        ("alter_column_default", lambda: d.alter_column_default(o, amount_default)),
        ("create_index", lambda: d.create_index(o, index)),
        ("drop_index", lambda: d.drop_index(o, "ix_amount")),
        ("comment_column", lambda: d.comment_column(o, note)),
        ("rename_table", lambda: d.rename_table(o, "orders2")),
        ("drop_column", lambda: d.drop_column(renamed, "extra2")),
        ("drop_table", lambda: d.drop_table(renamed)),
    ]

    con = duckdb.connect(":memory:")
    try:
        for label, make in batches:
            statements = list(make())
            assert statements, label + " rendered no statements"
            for sql in statements:
                try:
                    sqlglot.parse_one(sql, read="duckdb")
                except Exception as exc:  # pragma: no cover - failure path
                    raise AssertionError(label + " failed to parse: " + repr(sql) + ": " + repr(exc))
                try:
                    con.execute(sql)
                except Exception as exc:  # pragma: no cover - failure path
                    raise AssertionError(label + " failed to execute: " + repr(sql) + ": " + repr(exc))
    finally:
        con.close()

    grant = manifest_types.Grant(privilege="select", to=["analyst"])
    assert list(d.grant(o, grant)) == []