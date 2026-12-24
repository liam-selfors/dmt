# hotdocs-criterion: sha256:c43036b32f76a5f604ebafd45944d8a859c76d263a5dd0503abb872d5fe4c2f9
import importlib.util
import sys
from pathlib import Path

import sqlglot

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    repo_root = gen.parent
    base = repo_root / "gen" / "manifest-types"
    if not base.is_dir():
        base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True):
    return {
        "name": name,
        "type": type_,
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


def _node(unique_id, name, columns, primary_key=None, foreign_keys=None, checks=None):
    return {
        "unique_id": unique_id,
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
        "entity.shop.customer",
        "customer",
        [_column("id", "bigint", False)],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint", False),
            _column("line", "integer", False),
            _column("customer_id", "bigint", True),
            _column("amount", "decimal(18,2)", True),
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
        "metadata": mt.new_metadata(),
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


def _as_sql(value):
    if isinstance(value, (list, tuple)):
        assert len(value) == 1, value
        value = value[0]
    assert isinstance(value, str), value
    return value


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

    pk_q = _as_sql(dialect.integrity_query(orders, "primary_key", pk))
    fk_q = _as_sql(dialect.integrity_query(orders, "foreign_key", fk))
    ck_q = _as_sql(dialect.integrity_query(orders, "check", ck))
    nn_q = _as_sql(dialect.integrity_query(orders, "not_null", amount))

    for q in (pk_q, fk_q, ck_q, nn_q):
        parsed = sqlglot.parse_one(q)
        assert parsed is not None, q

    assert "GROUP BY id, line" in pk_q
    assert "HAVING COUNT(*) > 1" in pk_q
    assert "IS NULL" in pk_q

    assert "NOT EXISTS" in fk_q
    assert "core.customer" in fk_q

    assert ck_q == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_q == "SELECT * FROM core.orders WHERE amount IS NULL"