# hotdocs-criterion: sha256:8e055fac2ef1e0c09a38cdc396e75a71bd529472c093501c24fdb6d6ee7d5777
import importlib.util
import sys
import uuid
from pathlib import Path

import fastapi_models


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
        p for p in Path(fastapi_models.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


LONG_FK_NAME = "FK_Orders_Product_Secondary_Reference_" + ("X" * 32)
assert len(LONG_FK_NAME) == 70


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


def _node(name, columns, primary_key, foreign_keys):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "Core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _fk(name, column):
    return {
        "name": name,
        "columns": [column],
        "ref_unique_id": "entity.shop.product",
        "referenced_columns": ["product_id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _build(manifest_types, api_types):
    product = _node(
        "product",
        [_column("product_id", "bigint", nullable=False)],
        {"name": "pk_product", "columns": ["product_id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "orders",
        [
            _column("order_id", "bigint", nullable=False),
            _column("product_id", "bigint"),
            _column("alt_product_id", "bigint"),
        ],
        {"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        [
            _fk("FK_Orders_Product", "product_id"),
            _fk(LONG_FK_NAME, "alt_product_id"),
        ],
    )
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {
                "entity.shop.product": product,
                "entity.shop.orders": orders,
            },
        }
    )
    api = api_types.Api(
        title="shop",
        missing={
            "entity.shop.product": "unknown_product",
            "entity.shop.orders": "no_order",
        },
    )
    return manifest, api


def _import_tables(tmp_path, quoting):
    manifest_types = _load_dependency("manifest-types")
    api_types = _load_dependency("api-types")
    dialect_core = _load_dependency("dialect-core")
    manifest, api = _build(manifest_types, api_types)
    dialect = dialect_core.BaseDialect(quoting=quoting)
    dialect.bind(manifest)
    text = fastapi_models.tables_source(api, manifest, dialect)
    name = "fmod006_tables_" + uuid.uuid4().hex
    path = tmp_path / (name + ".py")
    path.write_text(text, encoding="utf-8")
    return load_module(str(path), name)


def test_references_without_quoting(tmp_path):
    module = _import_tables(tmp_path, quoting=False)
    expected = {
        ("core", "orders", "fk_orders_product"): "unknown_product",
        ("core", "orders", LONG_FK_NAME[:63].lower()): "unknown_product",
    }
    assert dict(module.REFERENCES) == expected


def test_references_with_quoting_keeps_declared_spelling(tmp_path):
    module = _import_tables(tmp_path, quoting=True)
    refs = dict(module.REFERENCES)
    assert ("Core", "orders", "FK_Orders_Product") in refs
    assert refs[("Core", "orders", "FK_Orders_Product")] == "unknown_product"
    assert ("core", "orders", "fk_orders_product") not in refs