# hotdocs-criterion: sha256:f9bdfe8956ef4e173e86accfd6b87c59fdbea202842b6d9c847a757e4235e62c
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_duckdb


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    here = Path(dialect_duckdb.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in [Path.cwd()] + list(Path.cwd().resolve().parents):
        if (p / "gen").is_dir():
            return p / "gen"
    raise AssertionError("no gen directory found above " + repr(str(here)))


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), module_name)


def column(name, type_text, *, nullable=True, default=None, accepted_values=None, description=""):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def node(name, *, description="", columns, primary_key=None, unique_keys=None,
         foreign_keys=None, checks=None, indexes=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "s",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def build_manifest(manifest_types):
    customer = node(
        "customer",
        description="Customers",
        columns=[
            column("id", "bigint", nullable=False),
            column("email", "string(320)", nullable=False),
            column("status", "string(10)", default="'new'", accepted_values=["new", "vip"]),
            column("created_at", "timestamp_tz", default="current_timestamp"),
        ],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_customer_email", "columns": ["email"], "enforcement": "auto"}],
    )
    orders = node(
        "orders",
        columns=[
            column("id", "bigint", nullable=False),
            column("customer_id", "bigint", nullable=False),
            column("amount", "decimal(10,2)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_amount", "expression": "amount >= 0", "enforcement": "auto"}],
        indexes=[{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
    )
    data = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(data)


def run_rows(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def find_node(catalog, name):
    nodes = field(catalog, "nodes")
    for n in nodes.values():
        if str(field(n, "name")).lower() == name:
            return n
    raise AssertionError("no catalog node named " + repr(name) + " in " + repr(list(nodes.keys())))


def columns_by_name(n):
    return {str(field(c, "name")).lower(): c for c in field(n, "columns")}


def test_ac_duck_005_catalog_round_trip():
    duckdb = pytest.importorskip("duckdb")
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")

    manifest = build_manifest(manifest_types)
    d = dialect_duckdb.dialect()
    d.bind(manifest)

    nodes = field(manifest, "nodes")
    ordered = [nodes["entity.shop.customer"], nodes["entity.shop.orders"]]

    statements = list(d.create_schema("s"))
    for n in ordered:
        resolved = dialect_core.resolve_enforcement(n, d.capabilities)
        modes = field(resolved, "modes")
        if field(n, "name") == "orders":
            assert modes["fk_orders_customer"] == "test"
        table_sql = list(d.create_table(n, modes))
        statements.extend(table_sql)
        for idx in field(n, "indexes"):
            idx_name = field(idx, "name")
            already = any(
                s.upper().startswith(("CREATE INDEX", "CREATE UNIQUE INDEX")) and idx_name in s
                for s in table_sql
            )
            if not already:
                statements.extend(d.create_index(n, idx))

    con = duckdb.connect(":memory:")
    for sql in statements:
        con.execute(sql)

    queries = d.introspection_queries(["s"])
    rows = {name: run_rows(con, sql) for name, sql in queries.items()}
    catalog = d.build_catalog(rows)

    customer = find_node(catalog, "customer")
    orders = find_node(catalog, "orders")

    # customer columns
    ccols = columns_by_name(customer)
    assert [str(field(c, "name")).lower() for c in field(customer, "columns")] == [
        "id", "email", "status", "created_at"]
    assert field(ccols["id"], "type") == "bigint"
    assert field(ccols["email"], "type") == "string"
    assert field(ccols["status"], "type") == "string"
    assert field(ccols["created_at"], "type") == "timestamp_tz"
    assert field(ccols["id"], "nullable") is False
    assert field(ccols["email"], "nullable") is False
    assert field(ccols["status"], "nullable") is True
    assert field(ccols["created_at"], "nullable") is True
    for c in ccols.values():
        assert field(c, "identity") is False
    assert field(ccols["status"], "default") == "'new'"
    assert field(ccols["created_at"], "default") == "current_timestamp"
    assert field(ccols["id"], "default") is None
    assert field(ccols["email"], "default") is None
    assert field(customer, "description") == "Customers"

    # orders columns
    ocols = columns_by_name(orders)
    assert [str(field(c, "name")).lower() for c in field(orders, "columns")] == [
        "id", "customer_id", "amount"]
    assert field(ocols["id"], "type") == "bigint"
    assert field(ocols["customer_id"], "type") == "bigint"
    assert field(ocols["amount"], "type") == "decimal(10,2)"
    assert field(ocols["customer_id"], "nullable") is False
    assert field(ocols["amount"], "nullable") is True

    # keys
    cpk = field(customer, "primary_key")
    assert cpk is not None
    assert [str(x).lower() for x in field(cpk, "columns")] == ["id"]
    opk = field(orders, "primary_key")
    assert opk is not None
    assert [str(x).lower() for x in field(opk, "columns")] == ["id"]
    assert any(
        [str(x).lower() for x in field(k, "columns")] == ["email"]
        for k in field(customer, "unique_keys")
    )

    # foreign keys: test mode, not declared
    assert list(field(orders, "foreign_keys")) == []

    # checks
    assert [field(k, "expression") for k in field(orders, "checks")] == ["amount >= 0"]
    assert [field(k, "expression") for k in field(customer, "checks")] == ["status IN ('new', 'vip')"]

    # indexes
    assert "ix_orders_customer_id" in [str(field(i, "name")).lower() for i in field(orders, "indexes")]