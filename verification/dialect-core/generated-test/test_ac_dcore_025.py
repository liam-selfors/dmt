# hotdocs-criterion: sha256:32b20022503e5eaa5f325203c202f2633ef3a291bc9b0fe553894932d765951c
"""AC-DCORE-025 (R-DCORE-017): tables differing only in case stay separate
catalog nodes marked with meta.case_clash, and align_names refuses a model
that names such a clash group."""

import importlib.util
import inspect
import sys
from pathlib import Path

import pytest

import dialect_core


EXPECTED_MESSAGE = (
    'tables shop."Orders", shop.orders differ only in case; '
    "dmt can't manage them"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types_from_gen():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _manifest_types(catalog):
    """The manifest-types module whose classes the component itself uses."""
    if not isinstance(catalog, dict):
        module = inspect.getmodule(type(catalog))
        if module is not None and all(
            hasattr(module, n) for n in ("Manifest", "Node", "Column", "ForeignKey")
        ):
            return module
    return _load_manifest_types_from_gen()


def _pg_class():
    class Pg(dialect_core.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    return Pg


def _pg():
    return _pg_class()()


def _rows():
    tables = []
    columns = []
    for name in ("Orders", "orders", "Customer"):
        tables.append({"table_schema": "shop", "table_name": name, "comment": None})
        columns.append(
            {
                "table_schema": "shop",
                "table_name": name,
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            }
        )
    return {"tables": tables, "columns": columns}


def _catalog():
    return _pg().build_catalog(_rows())


def _entity(mt, name, *, renamed_from=None, foreign_keys=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="shop",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        foreign_keys=list(foreign_keys or []),
        renamed_from=renamed_from,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def test_build_catalog_keeps_clashing_tables_apart():
    catalog = _catalog()
    nodes = field(catalog, "nodes")
    assert len(nodes) == 3
    assert set(nodes.keys()) == {
        "table.shop.Orders",
        "table.shop.orders",
        "table.shop.customer",
    }
    for uid in ("table.shop.Orders", "table.shop.orders"):
        meta = field(nodes[uid], "meta")
        assert meta["case_clash"] == ['shop."Orders"', "shop.orders"]
    customer_meta = field(nodes["table.shop.customer"], "meta")
    assert "case_clash" not in customer_meta


def test_align_names_ignores_clash_group_the_model_does_not_name():
    catalog = _catalog()
    mt = _manifest_types(catalog)
    manifest = _manifest(mt, [_entity(mt, "Customer")])
    dialect_core.align_names(manifest, catalog, _pg())


def test_align_names_raises_for_entity_in_clash_group():
    catalog = _catalog()
    mt = _manifest_types(catalog)
    manifest = _manifest(mt, [_entity(mt, "orders")])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(excinfo.value) == EXPECTED_MESSAGE


def test_align_names_raises_for_renamed_from_in_clash_group():
    catalog = _catalog()
    mt = _manifest_types(catalog)
    manifest = _manifest(mt, [_entity(mt, "order_line", renamed_from="orders")])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(excinfo.value) == EXPECTED_MESSAGE


def test_align_names_raises_for_foreign_key_target_in_clash_group():
    catalog = _catalog()
    mt = _manifest_types(catalog)
    target = _entity(mt, "ORDERS")
    fk = mt.ForeignKey(
        name="fk_order_line_orders",
        columns=["id"],
        ref_unique_id="entity.shop.ORDERS",
        referenced_columns=["id"],
    )
    child = _entity(mt, "order_line", foreign_keys=[fk])
    manifest = _manifest(mt, [child, target])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(excinfo.value) == EXPECTED_MESSAGE