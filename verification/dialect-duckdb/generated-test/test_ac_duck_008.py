# hotdocs-criterion: sha256:03fd6c2a7fea01ea2e92cd78c2387e8e22da53fe3891dd57b40768265de883e4
import copy
import importlib.util
import sys
from pathlib import Path

import duckdb
import sqlglot

import dialect_duckdb


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_field(value, name, new):
    if isinstance(value, dict):
        value[name] = new
    else:
        setattr(value, name, new)


def _gen_dir():
    return next(
        p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable=True, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _manifest_dict():
    node = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "x",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint", nullable=False),
            _column("amount", "decimal(10,2)"),
            _column("note", "string"),
        ],
        "primary_key": {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [{"name": "ix_amount", "columns": ["amount"], "unique": False}],
        "physical": {},
        "grants": [{"privilege": "select", "to": ["analyst"]}],
        "renamed_from": None,
        "original_file_path": "models/orders.yml",
    }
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
        "nodes": {"entity.shop.orders": node},
    }


def _col(node, name):
    return next(c for c in field(node, "columns") if field(c, "name") == name)


def test_ac_duck_008_full_ddl_sequence_parses_and_executes():
    d = dialect_duckdb.dialect()
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict(_manifest_dict())
    d.bind(manifest)
    o = field(manifest, "nodes")["entity.shop.orders"]

    resolved = dialect_core.resolve_enforcement(o, field(d, "capabilities"))
    modes = field(resolved, "modes")

    # Column added by add_column (nullable integer, later given a default).
    extra = copy.deepcopy(_col(o, "note"))
    set_field(extra, "name", "extra")
    set_field(extra, "type", "integer")
    set_field(extra, "nullable", True)
    set_field(extra, "default", None)
    set_field(extra, "description", "")

    # amount widened to decimal(12,2).
    amount_old = copy.deepcopy(_col(o, "amount"))
    amount_new = copy.deepcopy(amount_old)
    set_field(amount_new, "type", "decimal(12,2)")

    # amount made NOT NULL.
    amount_not_null = copy.deepcopy(amount_new)
    set_field(amount_not_null, "nullable", False)

    # extra given a default.
    extra_default = copy.deepcopy(extra)
    set_field(extra_default, "default", "0")

    # the renamed note column, now memo, commented "x".
    memo = copy.deepcopy(_col(o, "note"))
    set_field(memo, "name", "memo")
    set_field(memo, "description", "x")

    index = field(o, "indexes")[0]

    # node after rename_table
    o2 = copy.deepcopy(o)
    set_field(o2, "name", "orders2")

    steps = [
        ("create_schema", lambda: d.create_schema("core")),
        ("create_table", lambda: d.create_table(o, modes, indexes=False)),
        ("add_column", lambda: d.add_column(o, extra)),
        ("rename_column", lambda: d.rename_column(o, "note", "memo")),
        ("alter_column_type", lambda: d.alter_column_type(o, amount_new, old=amount_old)),
        ("alter_column_nullable", lambda: d.alter_column_nullable(o, amount_not_null)),
        ("alter_column_default", lambda: d.alter_column_default(o, extra_default)),
        ("create_index", lambda: d.create_index(o, index)),
        ("drop_index", lambda: d.drop_index(o, "ix_amount")),
        ("comment_column", lambda: d.comment_column(o, memo)),
        ("rename_table", lambda: d.rename_table(o, "orders2")),
        ("drop_column", lambda: d.drop_column(o2, "extra")),
        ("drop_table", lambda: d.drop_table(o2)),
    ]

    con = duckdb.connect(":memory:")
    try:
        for label, render in steps:
            statements = render()
            assert isinstance(statements, list), label
            assert statements, label + " rendered no statements"
            for sql in statements:
                assert isinstance(sql, str), label
                try:
                    sqlglot.parse_one(sql, read="duckdb")
                except Exception as exc:  # pragma: no cover - failure path
                    raise AssertionError(
                        label + " did not parse: " + repr(sql) + ": " + repr(exc)
                    )
                try:
                    con.execute(sql)
                except Exception as exc:  # pragma: no cover - failure path
                    raise AssertionError(
                        label + " did not execute: " + repr(sql) + ": " + repr(exc)
                    )
    finally:
        con.close()

    grant = field(o, "grants")[0]
    assert d.grant(o, grant) == []