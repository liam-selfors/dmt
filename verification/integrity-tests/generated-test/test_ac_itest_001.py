# hotdocs-criterion: sha256:92a387173bcb9d436737c77048c60bf692426a915871b1e9f205c9c52b10a1e5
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
    return next(p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(name, type_text, nullable):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, resource_type, name, schema, source_name, columns,
          primary_key=None, foreign_keys=None, checks=None, path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": "shop",
        "name": name, "database": None, "schema": schema, "source_name": source_name,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": checks or [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": path,
    }


def _build_manifest(manifest_types):
    orders = _node(
        "entity.shop.orders", "entity", "orders", "core", None,
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", True),
            _column("amount", "decimal(10,2)", True),
        ],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "source.shop.raw.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        checks=[{"name": "ck_orders_1", "expression": "amount >= 0", "enforcement": "auto"}],
        path="models/orders.yml",
    )
    customer = _node(
        "source.shop.raw.customer", "source", "customer", "raw", "raw",
        [_column("customer_id", "bigint", True)],
        path="models/sources.yml",
    )
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "source.shop.raw.customer": customer,
        },
    }
    return manifest_types.manifest_from_dict(d)


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_1": "informational",
    }
}


def _orders_tests(tests):
    return [t for t in tests if field(t, "unique_id") == "entity.shop.orders"]


def test_build_tests_excludes_native_unless_include_native():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    manifest = _build_manifest(manifest_types)
    first = integrity_tests.build_tests(manifest, MODES, dialect_core.BaseDialect())
    first_orders = _orders_tests(first)
    assert len(first_orders) == len(first)
    first_constraints = sorted(field(t, "constraint") for t in first_orders)
    assert first_constraints == ["ck_orders_1", "fk_orders_customer"]
    first_names = [field(t, "name") for t in first_orders]
    assert not any(n.startswith("not_null__") for n in first_names)

    manifest2 = _build_manifest(manifest_types)
    second = integrity_tests.build_tests(
        manifest2, MODES, dialect_core.BaseDialect(), include_native=True
    )
    second_orders = _orders_tests(second)
    second_constraints = set(field(t, "constraint") for t in second_orders)
    assert {"pk_orders", "fk_orders_customer", "ck_orders_1"} <= second_constraints
    second_names = [field(t, "name") for t in second_orders]
    assert "not_null__orders__id" in second_names
    not_null_names = sorted(n for n in second_names if n.startswith("not_null__"))
    assert not_null_names == ["not_null__orders__id"]
    assert len(second_orders) == 4