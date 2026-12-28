# hotdocs-criterion: sha256:0a63a40123e83dcfbd74847737f497ae696bd58ac58a2bcee7954c5ec87006a2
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    candidates = []
    repo_gen = Path(os.getcwd()) / "gen" / slug
    candidates.append(repo_gen)
    candidates.append(gen / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency " + slug + " not found")


def _manifest_types():
    path = _dependency_path("manifest-types").resolve()
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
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
            _column("amount", "decimal(10,2)"),
        ],
        primary_key={
            "name": "pk_orders",
            "columns": ["id", "line"],
            "enforcement": "auto",
        },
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
        checks=[
            {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
        ],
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


def _as_sql(q):
    if isinstance(q, (list, tuple)):
        assert len(q) == 1, q
        q = q[0]
    assert isinstance(q, str), q
    return q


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

    assert "GROUP BY id, line" in pk_q, pk_q
    assert "HAVING COUNT(*) > 1" in pk_q, pk_q
    assert "IS NULL" in pk_q, pk_q

    assert "NOT EXISTS" in fk_q, fk_q
    assert "core.customer" in fk_q, fk_q

    assert ck_q == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"
    assert nn_q == "SELECT * FROM core.orders WHERE amount IS NULL"