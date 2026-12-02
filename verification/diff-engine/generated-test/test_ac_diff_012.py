# hotdocs-criterion: sha256:0b151c8be8bf1f5955b811cc9b0eb42873854b7eeccdd67db4a994e52c37e0c3
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text="integer", nullable=True, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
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
        "meta": meta,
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


def test_changes_sorted_by_relation_then_kind_and_messages_name_relation():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")

    metadata = mt.new_metadata()

    desired = {
        "metadata": metadata,
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.b": _node(
                "entity.shop.b", "entity", "shop", "b",
                [_column("id")],
                path="models/b.yml",
            ),
            "entity.shop.a": _node(
                "entity.shop.a", "entity", "shop", "a",
                [_column("id"), _column("z")],
                checks=[{"name": "ck_a_id", "expression": "id >= 0", "enforcement": "native"}],
                path="models/a.yml",
            ),
        },
    }

    catalog = {
        "metadata": metadata,
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.a": _node(
                "table.core.a", "table", None, "a",
                [_column("id", physical="INTEGER"), _column("a", physical="INTEGER")],
                path=None,
            ),
        },
    }

    manifest = mt.manifest_from_dict(desired)
    catalog_manifest = mt.manifest_from_dict(catalog)

    dialect = dc.BaseDialect()
    modes = {}
    for uid, node in manifest.nodes.items():
        resolved = dc.resolve_enforcement(node, dialect.capabilities)
        modes[uid] = dict(field(resolved, "modes"))

    result = diff_engine.diff(manifest, catalog_manifest, dialect, modes)
    changes = list(field(result, "changes"))

    observed = [(field(c, "relation_key"), field(c, "kind")) for c in changes]
    assert observed == [
        ("core.a", "add_column"),
        ("core.a", "drop_column"),
        ("core.a", "add_constraint"),
        ("core.b", "create_table"),
    ], observed

    by_kind = {field(c, "kind"): c for c in changes}
    assert field(by_kind["add_column"], "column") == "z"
    assert field(by_kind["drop_column"], "column") == "a"

    for c in changes:
        message = field(c, "message")
        assert isinstance(message, str)
        assert field(c, "relation_key") in message, message