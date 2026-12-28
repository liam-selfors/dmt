# hotdocs-criterion: sha256:a8a32d33d3bbd0a67d63841f8f16d6c0722e3429a6e349ff8da2e5917de3bd43
"""AC-DCORE-025: tables that differ only in case are kept apart by build_catalog
and refused by align_names when the model names them (R-DCORE-017)."""

import importlib.util
import os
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
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Manifest"):
        return existing
    candidates = []
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            candidates.append(p)
    candidates.append(Path.cwd() / "gen")
    for gen in candidates:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            return load_module(str(path), "manifest_types")
    raise RuntimeError("manifest-types not found")


_PG = []


def _pg_class():
    if not _PG:
        class Pg(dialect_core.BaseDialect):
            def fold_identifier(self, name):
                return name.lower()

        _PG.append(Pg)
    return _PG[0]


def _pg():
    return _pg_class()()


def _column_row(table_name):
    return {
        "table_schema": "shop",
        "table_name": table_name,
        "column_name": "id",
        "ordinal_position": 1,
        "data_type": "integer",
        "is_nullable": "NO",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _rows():
    return {
        "tables": [
            {"table_schema": "shop", "table_name": "Orders", "comment": None},
            {"table_schema": "shop", "table_name": "orders", "comment": None},
            {"table_schema": "shop", "table_name": "Customer", "comment": None},
        ],
        "columns": [
            _column_row("Orders"),
            _column_row("orders"),
            _column_row("Customer"),
        ],
    }


def _catalog():
    return _pg().build_catalog(_rows())


EXPECTED_MESSAGE = (
    'tables shop."Orders", shop.orders differ only in case; '
    "dmt can't manage them"
)


def _entity(mt, name, renamed_from=None, foreign_keys=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="shop",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_" + name.lower(), columns=["id"]),
        unique_keys=[],
        foreign_keys=list(foreign_keys or []),
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=renamed_from,
        original_file_path="models/" + name.lower() + ".yml",
    )


def _manifest(mt, entities):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(e, "unique_id"): e for e in entities},
    )


def test_build_catalog_keeps_case_clashing_tables_apart():
    catalog = _catalog()
    nodes = field(catalog, "nodes")
    assert sorted(nodes.keys()) == sorted(
        ["table.shop.Orders", "table.shop.orders", "table.shop.customer"]
    )
    expected_clash = ['shop."Orders"', "shop.orders"]
    for uid in ("table.shop.Orders", "table.shop.orders"):
        meta = field(nodes[uid], "meta")
        assert meta.get("case_clash") == expected_clash
    assert "case_clash" not in field(nodes["table.shop.customer"], "meta")


def test_align_names_accepts_model_naming_only_unclashed_table():
    mt = _manifest_types()
    manifest = _manifest(mt, [_entity(mt, "Customer")])
    dialect_core.align_names(manifest, _catalog(), _pg())


def test_align_names_refuses_entity_in_clash_group():
    mt = _manifest_types()
    manifest = _manifest(mt, [_entity(mt, "orders")])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(manifest, _catalog(), _pg())
    assert str(exc.value) == EXPECTED_MESSAGE


def test_align_names_refuses_renamed_from_in_clash_group():
    mt = _manifest_types()
    manifest = _manifest(mt, [_entity(mt, "order_line", renamed_from="orders")])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(manifest, _catalog(), _pg())
    assert str(exc.value) == EXPECTED_MESSAGE


def test_align_names_refuses_foreign_key_target_in_clash_group():
    mt = _manifest_types()
    fk = mt.ForeignKey(
        name="fk_order_line_orders",
        columns=["id"],
        ref_unique_id="entity.shop.ORDERS",
        referenced_columns=["id"],
    )
    manifest = _manifest(
        mt,
        [
            _entity(mt, "order_line", foreign_keys=[fk]),
            _entity(mt, "ORDERS"),
        ],
    )
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(manifest, _catalog(), _pg())
    assert str(exc.value) == EXPECTED_MESSAGE