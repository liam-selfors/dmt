# hotdocs-criterion: sha256:5aa633d4f9be92bf5c25d7e96dbe066cda21398df3b3dc0e99b41fe465093ab4
"""AC-DIFF-002: a previously managed table missing from the manifest is
dropped, other unmatched catalog tables are unmanaged, and audit tables are
ignored entirely."""

import importlib.util
import json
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


def _gen_dirs():
    dirs = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in dirs:
                dirs.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_dirs():
        for s in (slug, "comp-" + slug):
            base = gen / s
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            for path in (flat, pkg):
                if path.is_file():
                    return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _column(name, type_text="bigint", nullable=False):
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


def _node(unique_id, resource_type, package, schema, name, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id")],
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


def _metadata(manifest_types):
    try:
        return manifest_types.new_metadata()
    except Exception:
        return {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        }


def _manifest(manifest_types, project_name, nodes):
    return manifest_types.manifest_from_dict(
        {
            "metadata": _metadata(manifest_types),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _catalog_table(name):
    return _node("table.core." + name, "table", None, "core", name, None)


def _as_text(value):
    try:
        return json.dumps(value, default=lambda o: getattr(o, "__dict__", repr(o)))
    except Exception:
        return repr(value)


def test_ac_diff_002_drop_previous_unmanaged_rest_ignore_audit():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    previous = _manifest(
        manifest_types,
        "shop",
        [
            _node(
                "entity.shop.old_orders",
                "entity",
                "shop",
                "core",
                "old_orders",
                "models/old_orders.yml",
            )
        ],
    )
    catalog = _manifest(
        manifest_types,
        None,
        [
            _catalog_table("old_orders"),
            _catalog_table("legacy"),
            _catalog_table("dmt_audit"),
            _catalog_table("dmt_deploy_lock"),
        ],
    )
    manifest = _manifest(manifest_types, "shop", [])
    dialect = dialect_core.BaseDialect()

    result = diff_engine.diff(manifest, catalog, dialect, {}, previous=previous)

    changes = list(field(result, "changes"))
    drops = [c for c in changes if field(c, "kind") == "drop_table"]
    assert len(drops) == 1, "expected one drop_table, got " + repr(changes)
    drop = drops[0]
    assert field(drop, "relation_key") == "core.old_orders"
    assert field(drop, "classification") == "destructive"
    assert field(drop, "unique_id") == "table.core.old_orders"

    assert list(field(result, "unmanaged")) == ["core.legacy"]

    for c in changes:
        for name in ("unique_id", "relation_key", "message", "detail", "column"):
            text = _as_text(field(c, name))
            assert "dmt_audit" not in text, repr(c)
            assert "dmt_deploy_lock" not in text, repr(c)
        assert "legacy" not in str(field(c, "relation_key")).replace(
            "old_orders", ""
        ), repr(c)

    for w in list(field(result, "warnings")):
        text = _as_text(w)
        assert "dmt_audit" not in text
        assert "dmt_deploy_lock" not in text