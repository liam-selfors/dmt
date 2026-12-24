# hotdocs-criterion: sha256:5f1a118536b8ce7480b29be66585c5c5a2083110a7f9d26a15ed4a7e3b6ee02b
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


def _gen_dirs():
    dirs = []
    here = Path(dialect_core.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
        cand = p / "gen"
        if cand.is_dir():
            dirs.append(cand)
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def _manifest_types():
    path = None
    for gen in _gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    assert path is not None, "manifest-types module not found"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _pg_class():
    class Pg(dialect_core.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    return Pg


def _pg():
    return _pg_class()()


def _column_row(schema, table):
    return {
        "table_schema": schema,
        "table_name": table,
        "column_name": "id",
        "ordinal_position": 1,
        "data_type": "INTEGER",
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
            _column_row("shop", "Orders"),
            _column_row("shop", "orders"),
            _column_row("shop", "Customer"),
        ],
    }


def _column_dict():
    return {
        "name": "id",
        "type": "integer",
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _entity(name, renamed_from=None, foreign_keys=None):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "shop",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column_dict()],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": renamed_from,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(entities):
    mt = _manifest_types()
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {e["unique_id"]: e for e in entities},
    }
    return mt.manifest_from_dict(d)


EXPECTED_MESSAGE = 'tables shop."Orders", shop.orders differ only in case; dmt can\'t manage them'


def _catalog():
    return _pg().build_catalog(_rows())


def test_build_catalog_keeps_case_clashing_tables():
    catalog = _catalog()
    nodes = field(catalog, "nodes")
    assert len(nodes) == 3
    assert set(nodes.keys()) == {"table.shop.Orders", "table.shop.orders", "table.shop.customer"}
    for uid in ("table.shop.Orders", "table.shop.orders"):
        node = nodes[uid]
        assert field(node, "unique_id") == uid
        meta = field(node, "meta")
        assert meta["case_clash"] == ['shop."Orders"', "shop.orders"]
    customer = nodes["table.shop.customer"]
    assert field(customer, "unique_id") == "table.shop.customer"
    assert "case_clash" not in field(customer, "meta")


def test_align_names_ignores_clash_group_the_model_does_not_name():
    catalog = _catalog()
    manifest = _manifest([_entity("Customer")])
    dialect_core.align_names(manifest, catalog, _pg())


def test_align_names_raises_for_entity_in_clash_group():
    catalog = _catalog()
    manifest = _manifest([_entity("orders")])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(exc.value) == EXPECTED_MESSAGE


def test_align_names_raises_for_renamed_from_in_clash_group():
    catalog = _catalog()
    manifest = _manifest([_entity("order_line", renamed_from="orders")])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(exc.value) == EXPECTED_MESSAGE


def test_align_names_raises_for_foreign_key_target_in_clash_group():
    catalog = _catalog()
    fk = {
        "name": "fk_order_line_orders",
        "columns": ["id"],
        "ref_unique_id": "entity.shop.ORDERS",
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }
    manifest = _manifest([
        _entity("order_line", foreign_keys=[fk]),
        _entity("ORDERS"),
    ])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(exc.value) == EXPECTED_MESSAGE