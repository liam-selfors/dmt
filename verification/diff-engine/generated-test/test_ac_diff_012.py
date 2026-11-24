# hotdocs-criterion: sha256:c6571e818785af164382c0c26a8d739e561bcbf346531ee34da316632217fe6b
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, physical=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": physical} if physical else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, checks=None, path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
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
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def test_changes_sorted_by_relation_kind_name_and_messages_name_relation():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    check = {"name": "ck_a_pos", "expression": "id >= 0", "enforcement": "auto"}
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.b": _node(
                "entity.shop.b", "entity", "shop", "b",
                [_column("id", "bigint")], path="models/b.yml",
            ),
            "entity.shop.a": _node(
                "entity.shop.a", "entity", "shop", "a",
                [_column("id", "bigint"), _column("z", "bigint")],
                checks=[check], path="models/a.yml",
            ),
        },
    }
    catalog_dict = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.a": _node(
                "table.core.a", "table", None, "a",
                [_column("id", "bigint", "BIGINT"), _column("a", "string", "VARCHAR")],
                path=None,
            ),
        },
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    catalog = mt.manifest_from_dict(catalog_dict)
    dialect = dc.BaseDialect()
    modes = {"entity.shop.a": {"ck_a_pos": "native"}, "entity.shop.b": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    observed = [(field(c, "relation_key"), field(c, "kind")) for c in changes]
    assert observed == [
        ("core.a", "add_column"),
        ("core.a", "drop_column"),
        ("core.a", "add_constraint"),
        ("core.b", "create_table"),
    ]

    by_kind = {field(c, "kind"): c for c in changes}
    assert field(by_kind["add_column"], "column") == "z"
    assert field(by_kind["drop_column"], "column") == "a"
    assert field(by_kind["add_constraint"], "constraint") == "ck_a_pos"

    for c in changes:
        msg = field(c, "message")
        assert isinstance(msg, str)
        assert field(c, "relation_key") in msg
    assert "z" in field(by_kind["add_column"], "message")
    assert "ck_a_pos" in field(by_kind["add_constraint"], "message")