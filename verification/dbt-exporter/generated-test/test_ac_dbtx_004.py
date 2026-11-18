# hotdocs-criterion: sha256:e3ae4964b24dbb7a3e744167e72d78973d7573b1f571fc0d06a0c0e39e7f3499
"""AC-DBTX-004: every exported YAML file loads with yaml.safe_load and two
export calls with equal inputs give equal results (R-DBTX-004)."""

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

import dbt_exporter

yaml = pytest.importorskip("yaml")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(path, module_name)


@pytest.fixture(scope="module")
def manifest_types():
    return _load_dependency("manifest-types")


@pytest.fixture(scope="module")
def dialect_core():
    return _load_dependency("dialect-core")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Manifest builders (plain dicts, converted by manifest_from_dict)
# ---------------------------------------------------------------------------


def _column(name, type_, *, nullable=True, description="", classification=None,
            accepted_values=None, tags=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": classification,
        "tags": list(tags or []),
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def _key(name, columns):
    return {"name": name, "columns": list(columns), "enforcement": "auto"}


def _fk(name, columns, ref_unique_id, referenced_columns):
    return {
        "name": name,
        "columns": list(columns),
        "ref_unique_id": ref_unique_id,
        "referenced_columns": list(referenced_columns),
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(name, schema, columns, *, database=None, description="", tags=None,
          owner=None, subject_area=None, primary_key=None, unique_keys=None,
          foreign_keys=None, checks=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": database,
        "schema": schema,
        "source_name": None,
        "description": description,
        "subject_area": subject_area,
        "tags": list(tags or []),
        "owner": owner,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": list(unique_keys or []),
        "foreign_keys": list(foreign_keys or []),
        "checks": list(checks or []),
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict(nodes):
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
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def _simple_two_schemas():
    customer = _node(
        "customer",
        "core",
        [
            _column("customer_id", "bigint", nullable=False),
            _column("email", "string(200)"),
        ],
        primary_key=_key("pk_customer", ["customer_id"]),
    )
    orders = _node(
        "orders",
        "sales",
        [
            _column("order_id", "bigint", nullable=False),
            _column("customer_id", "bigint", nullable=False),
        ],
        primary_key=_key("pk_orders", ["order_id"]),
        foreign_keys=[
            _fk("fk_orders_customer", ["customer_id"], "entity.shop.customer",
                ["customer_id"])
        ],
    )
    return _manifest_dict([customer, orders])


def _rich_two_schemas():
    customer = _node(
        "customer",
        "core",
        [
            _column("customer_id", "bigint", nullable=False,
                    description="Surrogate key: unique per customer"),
            _column("email", "string(200)", nullable=False,
                    description="E-mail 'address' with \"quotes\" & # hash",
                    classification="pii"),
            _column("status", "string(20)",
                    accepted_values=["active", "inactive", "yes", "no", "on",
                                     "null", "1"]),
            _column("country", "char(2)", description="ISO code — résumé ✓"),
            _column("region", "string"),
        ],
        database="analytics",
        description="Customers.\nSecond line: with colon and - dash",
        tags=["pii", "core"],
        owner="data-team@example.com",
        subject_area="crm",
        primary_key=_key("pk_customer", ["customer_id"]),
        unique_keys=[
            _key("uq_customer_email", ["email"]),
            _key("uq_customer_country_region", ["country", "region"]),
        ],
        checks=[{"name": "ck_customer_1", "expression": "length(email) > 3",
                 "enforcement": "auto"}],
    )
    product = _node(
        "product",
        "core",
        [
            _column("sku", "string(40)", nullable=False),
            _column("price", "decimal(10,2)", nullable=False),
            _column("active", "boolean"),
        ],
        primary_key=_key("pk_product", ["sku"]),
    )
    orders = _node(
        "orders",
        "sales",
        [
            _column("order_id", "bigint", nullable=False),
            _column("line_no", "integer", nullable=False),
            _column("customer_id", "bigint", nullable=False),
            _column("sku", "string(40)"),
            _column("amount", "decimal(12,2)", description="{{ not jinja }} %s"),
            _column("ordered_at", "timestamp"),
            _column("ship_date", "date"),
            _column("priority", "integer", accepted_values=[1, 2, 3]),
        ],
        tags=["finance"],
        primary_key=_key("pk_orders", ["order_id", "line_no"]),
        foreign_keys=[
            _fk("fk_orders_customer", ["customer_id"], "entity.shop.customer",
                ["customer_id"]),
            _fk("fk_orders_product", ["sku"], "entity.shop.product", ["sku"]),
        ],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0",
                 "enforcement": "auto"}],
    )
    return _manifest_dict([orders, product, customer])


MANIFESTS = {
    "simple": _simple_two_schemas,
    "rich": _rich_two_schemas,
}


def _build(manifest_types, dialect_core, builder):
    manifest = manifest_types.manifest_from_dict(copy.deepcopy(builder()))
    dialect = dialect_core.BaseDialect()
    return manifest, dialect


def _assert_yaml_files_load(result, *, only_yml):
    assert isinstance(result, dict)
    assert result, "export returned no files"
    for path, text in result.items():
        assert isinstance(path, str)
        assert isinstance(text, str)
        if only_yml and not path.endswith((".yml", ".yaml")):
            continue
        loaded = yaml.safe_load(text)
        assert isinstance(loaded, dict), path


@pytest.mark.parametrize("name", sorted(MANIFESTS))
@pytest.mark.parametrize("dbt_utils", [True, False])
def test_every_file_loads_and_two_calls_equal(manifest_types, dialect_core,
                                              name, dbt_utils):
    builder = MANIFESTS[name]

    manifest1, dialect1 = _build(manifest_types, dialect_core, builder)
    manifest2, dialect2 = _build(manifest_types, dialect_core, builder)

    first = dbt_exporter.export(manifest1, dialect1, dbt_utils=dbt_utils)
    second = dbt_exporter.export(manifest2, dialect2, dbt_utils=dbt_utils)

    _assert_yaml_files_load(first, only_yml=False)
    _assert_yaml_files_load(second, only_yml=False)

    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first

    assert first == second
    for path in first:
        assert first[path].encode("utf-8") == second[path].encode("utf-8")


@pytest.mark.parametrize("name", sorted(MANIFESTS))
def test_same_inputs_object_twice_equal(manifest_types, dialect_core, name):
    manifest, dialect = _build(manifest_types, dialect_core, MANIFESTS[name])

    first = dbt_exporter.export(manifest, dialect)
    second = dbt_exporter.export(manifest, dialect)

    _assert_yaml_files_load(first, only_yml=False)
    _assert_yaml_files_load(second, only_yml=False)
    assert first == second


@pytest.mark.parametrize("name", sorted(MANIFESTS))
def test_with_contracts_yaml_files_load_and_two_calls_equal(manifest_types,
                                                            dialect_core, name):
    builder = MANIFESTS[name]

    manifest1, dialect1 = _build(manifest_types, dialect_core, builder)
    manifest2, dialect2 = _build(manifest_types, dialect_core, builder)

    first = dbt_exporter.export(manifest1, dialect1, contracts=True)
    second = dbt_exporter.export(manifest2, dialect2, contracts=True)

    _assert_yaml_files_load(first, only_yml=True)
    _assert_yaml_files_load(second, only_yml=True)

    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first
    assert "models/core/_contracts.yml" in first
    assert "models/sales/_contracts.yml" in first

    assert first == second