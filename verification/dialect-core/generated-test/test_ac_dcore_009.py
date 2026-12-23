# hotdocs-criterion: sha256:e696f504d3abc570d835484ae44fc7bfe3490ca919a568bb02848d4fc64e9961
import importlib.util
import sys
from pathlib import Path

import sqlglot

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text, nullable=True):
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
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, primary_key=None, foreign_keys=None, checks=None):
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(mt):
    customer = _node(
        "customer",
        [_column("id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "orders",
        [
            _column("id", "bigint", nullable=False),
            _column("line", "integer", nullable=False),
            _column("customer_id", "bigint"),
            _column("amount", "decimal(10,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id", "line"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "entity.shop.customer",
                "referenced_columns": ["id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def _as_sql(result):
    if isinstance(result, (list, tuple)):
        assert len(result) == 1, result
        result = result[0]
    assert isinstance(result, str), result
    return result


def _parses(sql):
    parsed = sqlglot.parse_one(sql)
    assert parsed is not None


def test_ac_dcore_009_integrity_queries():
    mt = _manifest_types()
    manifest = _build_manifest(mt)

    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]

    pk = field(orders, "primary_key")
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]
    amount = next(c for c in field(orders, "columns") if field(c, "name") == "amount")

    pk_sql = _as_sql(dialect.integrity_query(orders, "primary_key", pk))
    fk_sql = _as_sql(dialect.integrity_query(orders, "foreign_key", fk))
    ck_sql = _as_sql(dialect.integrity_query(orders, "check", ck))
    nn_sql = _as_sql(dialect.integrity_query(orders, "not_null", amount))

    for sql in (pk_sql, fk_sql, ck_sql, nn_sql):
        _parses(sql)

    assert "GROUP BY id, line" in pk_sql
    assert "HAVING COUNT(*) > 1" in pk_sql
    assert "IS NULL" in pk_sql

    assert "NOT EXISTS" in fk_sql
    assert "core.customer" in fk_sql

    assert ck_sql == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_sql == "SELECT * FROM core.orders WHERE amount IS NULL"