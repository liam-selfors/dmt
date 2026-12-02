# hotdocs-criterion: sha256:c937e5ae1390728ed9697d385ffbb4f8fe993b4db1bcf0555015dd56542ffb2a
import importlib.util
import sys
from pathlib import Path

import integrity_tests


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
        p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and str(Path(existing_file).resolve()) == resolved:
            return existing
    return load_module(str(path), module_name)


def _node(unique_id, resource_type, name, schema, columns, **extra):
    node = {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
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
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }
    node.update(extra)
    return node


def _column(name, type_, nullable):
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


def _manifest():
    manifest_types = _load_dependency("manifest-types")
    customer = _node(
        "source.shop.raw.customer",
        "source",
        "customer",
        "raw",
        [_column("customer_id", "bigint", False)],
        source_name="raw",
    )
    orders = _node(
        "entity.shop.orders",
        "entity",
        "orders",
        "core",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", True),
            _column("amount", "decimal(10,2)", True),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_orders_customer",
                "columns": ["customer_id"],
                "ref_unique_id": "source.shop.raw.customer",
                "referenced_columns": ["customer_id"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": True,
                "enforcement": "auto",
            }
        ],
        checks=[
            {"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}
        ],
    )
    data = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "source.shop.raw.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return manifest_types.manifest_from_dict(data)


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_1": "informational",
    }
}


def test_build_tests_skips_native_unless_include_native():
    dialect_core = _load_dependency("dialect-core")

    manifest = _manifest()
    first = integrity_tests.build_tests(manifest, MODES, dialect_core.BaseDialect())

    first_constraints = [field(t, "constraint") for t in first]
    assert sorted(first_constraints) == ["ck_orders_1", "fk_orders_customer"]
    for t in first:
        assert field(t, "unique_id") == "entity.shop.orders"
        assert field(t, "mode") == MODES["entity.shop.orders"][field(t, "constraint")]
    kinds_first = {field(t, "constraint"): field(t, "kind") for t in first}
    assert kinds_first["fk_orders_customer"] == "foreign_key"
    assert kinds_first["ck_orders_1"] == "check"

    manifest2 = _manifest()
    second = integrity_tests.build_tests(
        manifest2, MODES, dialect_core.BaseDialect(), include_native=True
    )

    second_constraints = sorted(field(t, "constraint") for t in second)
    assert second_constraints == sorted(
        ["ck_orders_1", "fk_orders_customer", "pk_orders", "id"]
    )

    pk_tests = [t for t in second if field(t, "constraint") == "pk_orders"]
    assert len(pk_tests) == 1
    assert field(pk_tests[0], "mode") == "native"
    assert field(pk_tests[0], "kind") == "primary_key"

    nn_tests = [t for t in second if field(t, "name") == "not_null__orders__id"]
    assert len(nn_tests) == 1
    nn = nn_tests[0]
    assert field(nn, "constraint") == "id"
    assert field(nn, "mode") == "native"
    assert field(nn, "kind") == "not_null"
    assert field(nn, "unique_id") == "entity.shop.orders"