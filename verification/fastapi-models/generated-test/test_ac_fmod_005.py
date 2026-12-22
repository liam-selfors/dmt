# hotdocs-criterion: sha256:1600cb987367731cf5a85af79ebd6ae25133c28a0c8f1212c198cb8b91aa9d06
# AC-FMOD-005 / R-FMOD-005: tables_source returns an importable module whose
# TABLES hold every entity, with stored names per the dialect's quoting,
# server defaults that let an insert leave identity/default columns out,
# foreign keys that `join` finds, and no side effect on a database.
import copy
import importlib.util
import os
import sys
import types
import uuid
from pathlib import Path

import pytest

import fastapi_models


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _start_dirs():
    dirs = []
    own_file = Path(fastapi_models.__file__)
    dirs.append(own_file.parent)
    try:
        dirs.append(own_file.resolve().parent)
    except OSError:
        pass
    test_file = Path(__file__)
    dirs.append(test_file.parent)
    try:
        dirs.append(test_file.resolve().parent)
    except OSError:
        pass
    dirs.append(Path(os.getcwd()))
    try:
        dirs.append(Path(os.getcwd()).resolve())
    except OSError:
        pass
    for entry in sys.path:
        if entry:
            try:
                dirs.append(Path(entry).resolve())
            except OSError:
                pass
    return dirs


def _gen_roots():
    roots = []
    seen = set()
    for d in _start_dirs():
        for p in [d] + list(d.parents):
            for cand in ([p] if p.name == "gen" else []) + [p / "gen"]:
                key = str(cand)
                if key in seen:
                    continue
                seen.add(key)
                if cand.is_dir():
                    roots.append(cand)
    return roots


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    for root in _gen_roots():
        for dirname in (slug, "comp-" + slug):
            base = root / dirname
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                yield flat
            elif pkg.is_file():
                yield pkg


def _from_target(module_name):
    # A dependency fastapi_models already loaded, so classes are shared.
    for value in vars(fastapi_models).values():
        if isinstance(value, types.ModuleType):
            name = getattr(value, "__name__", "")
            if name == module_name or name.endswith("." + module_name):
                return value
    return None


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    found = _from_target(module_name)
    if found is not None:
        return found
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for path in _candidate_paths(slug):
        return load_module(str(path), module_name)
    pytest.fail("cannot locate dependency " + slug)


def import_source(text, directory):
    name = "dmt_tables_" + uuid.uuid4().hex
    path = Path(directory) / (name + ".py")
    path.write_text(text, encoding="utf-8")
    return load_module(str(path), name)


def column(name, type_, nullable=True, default=None, identity=False):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def node(unique_id, resource_type, name, schema, columns, primary_key=None,
         foreign_keys=None, source_name=None, original_file_path="models/shop.yml"):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


CUSTOMER_ID = "entity.shop.Customer"
ORDERS_ID = "entity.shop.orders"
SOURCE_ID = "source.shop.raw.payments"


def manifest_dict(manifest_types, api_dict):
    customer = node(
        CUSTOMER_ID, "entity", "Customer", "Core",
        [
            column("Id", "bigint", nullable=False, identity=True),
            column("Name", "string(20)"),
            column("joined", "date", default="current_date"),
        ],
        primary_key={"name": "pk_customer", "columns": ["Id"], "enforcement": "auto"},
        original_file_path="models/customer.yml",
    )
    orders = node(
        ORDERS_ID, "entity", "orders", "Core",
        [
            column("id", "bigint", nullable=False),
            column("customer_id", "bigint"),
            column("order", "string(5)"),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": CUSTOMER_ID,
            "referenced_columns": ["Id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        original_file_path="models/orders.yml",
    )
    source = node(
        SOURCE_ID, "source", "payments", "raw",
        [column("payment_id", "bigint", nullable=False)],
        source_name="raw",
        original_file_path="models/sources.yml",
    )
    return {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {CUSTOMER_ID: customer, ORDERS_ID: orders, SOURCE_ID: source},
        "api": api_dict,
    }


@pytest.fixture
def deps():
    return {
        "manifest_types": load_dependency("manifest-types"),
        "api_types": load_dependency("api-types"),
        "dialect_core": load_dependency("dialect-core"),
    }


@pytest.fixture
def built(deps):
    api_types = deps["api_types"]
    manifest_types = deps["manifest_types"]
    api = api_types.api_from_dict({"title": "shop"})
    raw = manifest_dict(manifest_types, api_types.api_to_dict(api))
    manifest = manifest_types.manifest_from_dict(copy.deepcopy(raw))
    return api, manifest, raw


def test_tables_unquoted_names(deps, built, tmp_path):
    api, manifest, _ = built
    dialect = deps["dialect_core"].BaseDialect(quoting=False).bind(manifest)
    text = fastapi_models.tables_source(api, manifest, dialect)
    module = import_source(text, tmp_path)

    tables = module.TABLES
    assert list(tables.keys()) == ["Customer", "orders"]

    customer = tables["Customer"]
    assert customer.name == "customer"
    assert customer.schema == "core"
    assert [c.key for c in customer.columns] == ["Id", "Name", "joined"]
    assert [c.name for c in customer.columns] == ["id", "name", "joined"]

    orders = tables["orders"]
    assert orders.c["order"].name == "order"


def test_tables_work_on_duckdb(deps, built, tmp_path):
    duckdb = pytest.importorskip("duckdb")
    import sqlalchemy

    manifest_types = deps["manifest_types"]
    dialect_core = deps["dialect_core"]
    api, manifest, raw = built

    dialect = dialect_core.BaseDialect(quoting=False).bind(manifest)
    module = import_source(fastapi_models.tables_source(api, manifest, dialect), tmp_path)
    customer = module.TABLES["Customer"]
    orders = module.TABLES["orders"]

    # DuckDB has no identity columns: make Customer with an id default instead.
    ddl_raw = copy.deepcopy(raw)
    id_col = ddl_raw["nodes"][CUSTOMER_ID]["columns"][0]
    id_col["identity"] = False
    id_col["default"] = "nextval('Core.customer_id_seq')"
    ddl_manifest = manifest_types.manifest_from_dict(ddl_raw)
    ddl_dialect = dialect_core.BaseDialect(quoting=False).bind(ddl_manifest)
    ddl_nodes = field(ddl_manifest, "nodes")

    statements = list(ddl_dialect.create_schema("Core"))
    statements.append("CREATE SEQUENCE Core.customer_id_seq")
    for uid in (CUSTOMER_ID, ORDERS_ID):
        n = ddl_nodes[uid]
        resolved = dialect_core.resolve_enforcement(n, ddl_dialect.capabilities)
        statements.extend(ddl_dialect.create_table(n, field(resolved, "modes")))

    db_path = tmp_path / "shop.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        for statement in statements:
            con.execute(statement)
    finally:
        con.close()

    engine = sqlalchemy.create_engine("duckdb:///" + str(db_path))
    try:
        with engine.begin() as conn:
            conn.execute(customer.insert().values({"Name": "Ada"}))
        with engine.connect() as conn:
            rows = conn.execute(sqlalchemy.select(customer)).fetchall()
        assert len(rows) == 1
        row = rows[0]._mapping
        assert row[customer.c["Name"]] == "Ada"
        assert row[customer.c["Id"]] is not None
        assert row[customer.c["joined"]] is not None
        customer_id = row[customer.c["Id"]]

        with engine.begin() as conn:
            conn.execute(orders.insert().values(
                {"id": 1, "customer_id": customer_id, "order": "ab"}
            ))
        query = sqlalchemy.select(orders.c["order"], customer.c["Name"]).select_from(
            orders.join(customer)
        )
        with engine.connect() as conn:
            joined = conn.execute(query).fetchall()
        assert len(joined) == 1
        assert joined[0]._mapping[orders.c["order"]] == "ab"
        assert joined[0]._mapping[customer.c["Name"]] == "Ada"
    finally:
        engine.dispose()

    # Importing the module (and using its tables) on an empty database
    # leaves it empty.
    empty_path = tmp_path / "empty.duckdb"
    empty_engine = sqlalchemy.create_engine("duckdb:///" + str(empty_path))
    try:
        def snapshot():
            with empty_engine.connect() as conn:
                tables = conn.execute(sqlalchemy.text(
                    "SELECT table_schema, table_name FROM information_schema.tables "
                    "ORDER BY 1, 2"
                )).fetchall()
                schemata = conn.execute(sqlalchemy.text(
                    "SELECT schema_name FROM information_schema.schemata ORDER BY 1"
                )).fetchall()
            return [tuple(r) for r in tables], [tuple(r) for r in schemata]

        before = snapshot()
        assert before[0] == []
        fresh = import_source(
            fastapi_models.tables_source(api, manifest, dialect), tmp_path
        )
        for table in fresh.TABLES.values():
            str(sqlalchemy.select(table).compile(dialect=empty_engine.dialect))
        after = snapshot()
        assert after == before
        assert after[0] == []
    finally:
        empty_engine.dispose()


def test_tables_quoted_names(deps, built, tmp_path):
    api, manifest, _ = built
    dialect = deps["dialect_core"].BaseDialect(quoting=True).bind(manifest)
    module = import_source(fastapi_models.tables_source(api, manifest, dialect), tmp_path)

    tables = module.TABLES
    assert list(tables.keys()) == ["Customer", "orders"]
    customer = tables["Customer"]
    assert customer.name == "Customer"
    assert customer.schema == "Core"
    assert customer.c["Id"].name == "Id"