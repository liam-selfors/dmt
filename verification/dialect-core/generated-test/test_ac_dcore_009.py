# hotdocs-criterion: sha256:b55d5bba8cda34b724cb3d56da98a0313ea848cac16d0eb8f5a70499fb3270c5
import importlib.util
import os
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


def _gen_dir():
    here = Path(dialect_core.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in Path(__file__).resolve().parents:
        cand = p / "gen"
        if cand.is_dir():
            return cand
    raise RuntimeError("cannot locate gen directory")


def _manifest_types():
    gen = _gen_dir()
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
        [_column("id", "bigint", nullable=False)],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("id", "bigint", nullable=False),
            _column("line", "integer", nullable=False),
            _column("customer_id", "bigint"),
            _column("amount", "decimal(18,2)"),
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


def _norm(s):
    return " ".join(s.split())


def test_ac_dcore_009_integrity_queries():
    mt = _manifest_types()
    manifest = _build_manifest(mt)
    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]

    pk = field(orders, "primary_key")
    fk = field(orders, "foreign_keys")[0]
    ck = field(orders, "checks")[0]
    amount = [c for c in field(orders, "columns") if field(c, "name") == "amount"][0]

    pk_q = dialect.integrity_query(orders, "primary_key", pk)
    fk_q = dialect.integrity_query(orders, "foreign_key", fk)
    ck_q = dialect.integrity_query(orders, "check", ck)
    nn_q = dialect.integrity_query(orders, "not_null", amount)

    for q in (pk_q, fk_q, ck_q, nn_q):
        assert isinstance(q, str)
        parsed = sqlglot.parse_one(q)
        assert parsed is not None

    pk_n = _norm(pk_q)
    assert "GROUP BY id, line" in pk_n
    assert "HAVING COUNT(*) > 1" in pk_n
    assert "IS NULL" in pk_n

    fk_n = _norm(fk_q)
    assert "NOT EXISTS" in fk_n
    assert "core.customer" in fk_n

    assert ck_q == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_q == "SELECT * FROM core.orders WHERE amount IS NULL"