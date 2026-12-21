# hotdocs-criterion: sha256:b695bb82ddc29e4a475e9ccd709fb305651cf139fea8b1e24fd3282c519ec8c6
"""AC-DIFF-005: matched-column nullability, default, comment and identity diffs."""

import copy
import dataclasses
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable, default, identity, description, physical=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": physical} if physical else {},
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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "ac-diff-005",
    }


def _manifest(project_name, node):
    return {
        "metadata": _metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {field(node, "unique_id") if not isinstance(node, dict) else node["unique_id"]: node},
    }


def test_ac_diff_005_matched_column_differences():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    dialect = dialect_core.BaseDialect()
    # Use a private copy of the capabilities so shared state is never mutated.
    caps = copy.deepcopy(dialect.capabilities)
    caps = dataclasses.replace(caps, comments=True)
    dialect.capabilities = caps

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

    manifest = manifest_types.manifest_from_dict(_manifest("shop", desired_node))
    catalog = manifest_types.manifest_from_dict(_manifest(None, catalog_node))

    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.t": {}})

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))

    def kinds_for(kind):
        return [c for c in changes if field(c, "kind") == kind]

    nullable_changes = [
        c for c in kinds_for("alter_column_nullable") if field(c, "column") == "x"
    ]
    assert len(nullable_changes) == 1, changes
    assert field(nullable_changes[0], "detail")["nullable"] is False
    assert field(nullable_changes[0], "classification") == "safe"

    column_comment = [
        c for c in kinds_for("alter_column_comment") if field(c, "column") == "x"
    ]
    assert len(column_comment) == 1, changes

    table_comment = kinds_for("alter_table_comment")
    assert len(table_comment) == 1, changes

    assert kinds_for("alter_column_default") == [], changes

    # Identity mismatch on y produces no change for y at all.
    assert [c for c in changes if field(c, "column") == "y"] == [], changes

    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings