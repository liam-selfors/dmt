# hotdocs-criterion: sha256:bd427f8fd0db47dad69fbf281b91b113f17d38bcc42dafcf589d3af98d36c28b
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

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
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_, nullable=True, description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, columns, primary_key=None, foreign_keys=None,
          indexes=None, description=""):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.customer",
        "customer",
        [_column("customer_id", "bigint", nullable=False, description="Customer key")],
        primary_key={"name": "pk_customer", "columns": ["customer_id"], "enforcement": "auto"},
        description="Customers",
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        [
            _column("order_id", "bigint", nullable=False, description="Order key"),
            _column("customer_id", "bigint", nullable=False, description="Customer"),
            _column("amount", "decimal(18,2)", description="Amount"),
        ],
        primary_key={"name": "pk_orders", "columns": ["order_id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer",
            "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer",
            "referenced_columns": ["customer_id"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        indexes=[{"name": "ix_orders_customer_id", "columns": ["customer_id"], "unique": False}],
        description="All orders placed",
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
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    }
    return mt.manifest_from_dict(data)


def _restricted_capabilities():
    base = field(dialect_core.BaseDialect(), "capabilities")
    alter_add = dict(field(base, "alter_add"))
    alter_add["foreign_key"] = False
    changes = {
        "indexes": False,
        "comments": False,
        "rename_column": False,
        "alter_add": alter_add,
    }
    if isinstance(base, dict):
        new = dict(base)
        new.update(changes)
        return new
    if dataclasses.is_dataclass(base):
        return dataclasses.replace(base, **changes)
    values = {f.name: getattr(base, f.name) for f in dataclasses.fields(dialect_core.Capabilities)}
    values.update(changes)
    return dialect_core.Capabilities(**values)


def _make_dialect(caps):
    class RestrictedDialect(dialect_core.BaseDialect):
        capabilities = caps

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            try:
                self.capabilities = caps
            except AttributeError:
                pass

    return RestrictedDialect()


def test_unsupported_renderers_return_empty_or_raise():
    caps = _restricted_capabilities()
    manifest = _build_manifest()
    dialect = _make_dialect(caps)
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    got = field(dialect, "capabilities")
    assert field(got, "indexes") is False
    assert field(got, "comments") is False
    assert field(got, "rename_column") is False
    assert field(got, "alter_add")["foreign_key"] is False

    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    index = field(orders, "indexes")[0]
    fk = field(orders, "foreign_keys")[0]

    assert dialect.create_index(orders, index) == []
    assert dialect.comment_table(orders) == []

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.rename_column(orders, "amount", "total")

    with pytest.raises(dialect_core.UnsupportedOperation):
        dialect.add_constraint(orders, "foreign_key", fk, "native")