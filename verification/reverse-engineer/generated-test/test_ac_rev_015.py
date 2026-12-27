# hotdocs-criterion: sha256:410d42cc5869ff4d242e8d7b0441e2b66d7403492973a91eacaa011c88b759cc
import importlib.util
import os
import re
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _col(name, type_, nullable=True, default=None, default_printed=None):
    c = {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }
    if default_printed is not None:
        c["default_printed"] = default_printed
    return c


def _node(unique_id, schema, name, columns, meta=None, primary_key=None,
          unique_keys=None, foreign_keys=None, checks=None, indexes=None):
    return {
        "unique_id": unique_id,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": meta or {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": unique_keys or [],
        "foreign_keys": foreign_keys or [],
        "checks": checks or [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _manifest(mt, nodes, platform=None):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    if platform is not None:
        d["platform"] = platform
    return mt.manifest_from_dict(d)


def _catalog(mt):
    unmodelled = [
        {"kind": "column", "name": "ip", "reason": "type inet can't be modelled yet"},
        {"kind": "column", "name": "twice", "reason": "a generated column can't be modelled yet"},
        {"kind": "default", "name": "code", "reason": "its SQL has a string with a backslash or a line break"},
        {"kind": "unique", "name": "uq_ip", "reason": "it uses the column ip, which can't be modelled"},
        {"kind": "foreign_key", "name": "fk_far", "reason": "far"},
        {"kind": "check", "name": "ck_ip", "reason": "it uses the column ip, which can't be modelled"},
        {"kind": "index", "name": "ux_item_note", "reason": "an expression or partial index can't be modelled yet"},
    ]
    item = _node(
        "table.shop.item", "shop", "item",
        [
            _col("id", "integer", nullable=False),
            _col("ip", "INET"),
            _col("twice", "integer"),
            _col("code", "string", default="'a\\b' || 'c'",
                 default_printed="('a\\b'::text || 'c'::text)"),
        ],
        meta={"unmodelled": unmodelled},
        primary_key={"name": "pk_i", "columns": ["id"], "enforcement": "auto"},
        unique_keys=[{"name": "uq_ip", "columns": ["ip"], "enforcement": "auto"}],
        foreign_keys=[{
            "name": "fk_far", "columns": ["id"], "ref_unique_id": "table.auth.users",
            "referenced_columns": ["id"], "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        checks=[
            {"name": "ck_ip", "expression": "(ip IS NOT NULL)", "enforcement": "auto"},
            {"name": "ck_ok", "expression": "(id > 0)", "enforcement": "auto"},
            {"name": "ck_bad", "expression": "(gone > 0)", "enforcement": "auto"},
        ],
        indexes=[{"name": "ix_id", "columns": ["id"], "unique": False}],
    )
    order_line = _node(
        "table.shop.order line", "shop", "Order Line",
        [_col("id", "integer")],
        meta={"unmodelled": [
            {"kind": "table", "name": "Order Line", "reason": "its name can't be used in a model"},
        ]},
    )
    audit = _node("table.shop.dmt_audit", "shop", "dmt_audit", [_col("id", "integer")])
    platform = {"views": [
        {"schema": "shop", "name": "open_items", "kind": "view"},
        {"schema": "shop", "name": "totals", "kind": "materialized view"},
        {"schema": "shop", "name": "far", "kind": "foreign table"},
    ]}
    nodes = {
        "table.shop.item": item,
        "table.shop.order line": order_line,
        "table.shop.dmt_audit": audit,
    }
    return _manifest(mt, nodes, platform)


def _has_word(text, word):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])", text) is not None


def test_ac_rev_015_unmodelled_objects_left_out_and_listed():
    mt = _manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog, adapter_type="postgres")
    assert list(files.keys()) == ["shop/item.yml"]
    text = files["shop/item.yml"]

    assert _has_word(text, "id")
    assert _has_word(text, "code")
    assert not _has_word(text, "ip")
    assert not _has_word(text, "twice")
    assert "default" not in text
    assert "primary_key" in text
    assert "ck_ok" in text
    assert "ck_ip" not in text
    assert "ck_bad" not in text
    assert "gone" not in text
    assert "ix_id" in text
    assert "ux_item_note" not in text
    assert "unique_keys" not in text
    assert "foreign_keys" not in text
    assert "uq_ip" not in text
    assert "fk_far" not in text

    lines = reverse_engineer.skipped_objects(catalog, adapter_type="postgres")
    assert list(lines) == [
        "skipped column ip on shop.item: type inet can't be modelled yet",
        "skipped column twice on shop.item: a generated column can't be modelled yet",
        "skipped default of code on shop.item: its SQL has a string with a backslash or a line break",
        "skipped unique key uq_ip on shop.item: it uses the column ip, which can't be modelled",
        "skipped foreign key fk_far on shop.item: far",
        "skipped check ck_ip on shop.item: it uses the column ip, which can't be modelled",
        "skipped index ux_item_note on shop.item: an expression or partial index can't be modelled yet",
        "skipped check ck_bad on shop.item: it names gone, which isn't a column of the model",
        "skipped table shop.Order Line: its name can't be used in a model",
        "skipped view shop.open_items: dmt doesn't model views",
        "skipped materialized view shop.totals: dmt doesn't model views",
        "skipped foreign table shop.far: dmt doesn't model foreign tables",
    ]


def test_ac_rev_015_without_adapter_type_check_is_written():
    mt = _manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    assert list(files.keys()) == ["shop/item.yml"]
    assert "ck_bad" in files["shop/item.yml"]

    lines = reverse_engineer.skipped_objects(catalog)
    assert not any("ck_bad" in line for line in lines)


def test_ac_rev_015_nothing_left_out_returns_empty():
    mt = _manifest_types()
    plain = _node(
        "table.shop.plain", "shop", "plain",
        [_col("id", "integer", nullable=False), _col("qty", "integer")],
        primary_key={"name": "pk_plain", "columns": ["id"], "enforcement": "auto"},
        checks=[{"name": "ck_ok", "expression": "(id > 0)", "enforcement": "auto"}],
    )
    catalog = _manifest(mt, {"table.shop.plain": plain})
    assert reverse_engineer.skipped_objects(catalog, adapter_type="postgres") == []