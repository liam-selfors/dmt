# hotdocs-criterion: sha256:b7f065103c2791a10c04348ee2c9f15cc402849fd4057978ab00e4b0b8ad612c
import importlib.util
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
    resolved = str(path.resolve())
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if str(Path(existing.__file__).resolve()) == resolved:
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable, default, identity, description, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, description, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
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
        "original_file_path": original_file_path,
    }


def _manifest(project_name, nodes):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def test_ac_diff_005_matched_column_changes_and_identity_warning():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    dialect = dialect_core.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    desired_node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        "T2",
        [
            _column("x", "string", False, "'A'", False, "X col"),
            _column("y", "bigint", False, None, True, ""),
        ],
        "models/t.yml",
    )
    catalog_node = _node(
        "table.core.t",
        "table",
        None,
        "T",
        [
            _column("x", "string", True, "'a'", False, "", physical="VARCHAR"),
            _column("y", "bigint", False, None, False, "", physical="BIGINT"),
        ],
        None,
    )

    manifest = manifest_types.manifest_from_dict(
        _manifest("shop", {"entity.shop.t": desired_node})
    )
    catalog = manifest_types.manifest_from_dict(
        _manifest(None, {"table.core.t": catalog_node})
    )

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))
    kinds = [field(c, "kind") for c in changes]

    nullable_changes = [c for c in changes if field(c, "kind") == "alter_column_nullable"]
    assert len(nullable_changes) == 1, kinds
    nc = nullable_changes[0]
    assert field(nc, "column") == "x"
    assert field(field(nc, "detail"), "nullable") is False

    column_comments = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert any(field(c, "column") == "x" for c in column_comments), kinds

    table_comments = [c for c in changes if field(c, "kind") == "alter_table_comment"]
    assert len(table_comments) >= 1, kinds

    assert "alter_column_default" not in kinds, kinds

    assert any("cannot change identity of core.t.y" in str(w) for w in warnings), warnings