# hotdocs-criterion: sha256:f810ac3ace927235c6cd8bed70d3811eea958f7427851279fd42a78276b53873
import importlib.util
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _column(name, type_text, nullable):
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


def _entity(name, columns):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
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
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest_dict(nodes):
    return {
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
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def test_select_skips_drop_table_and_warns():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    # Desired: x is gone, y gains column "note".
    manifest = manifest_types.manifest_from_dict(
        _manifest_dict(
            [
                _entity(
                    "y",
                    [_column("id", "bigint", False), _column("note", "string", True)],
                )
            ]
        )
    )

    # Previous apply managed both x and y (so x must be dropped).
    previous = manifest_types.manifest_from_dict(
        _manifest_dict(
            [
                _entity("x", [_column("id", "bigint", False)]),
                _entity("y", [_column("id", "bigint", False)]),
            ]
        )
    )

    dialect = dialect_core.BaseDialect()
    rows = {
        "tables": [
            {"table_schema": "core", "table_name": "x", "comment": None},
            {"table_schema": "core", "table_name": "y", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "x",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "y",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "BIGINT",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
    }
    catalog = dialect.build_catalog(rows)

    p = migration_planner.plan(
        manifest,
        catalog,
        dialect,
        previous=previous,
        select=["entity.shop.y"],
    )

    steps = [s for s in field(p, "steps") if field(s, "phase") != "create_schema"]
    assert steps, "expected an add_column step for core.y"
    for s in steps:
        assert field(s, "kind") == "add_column"
        assert field(s, "unique_id") == "entity.shop.y"
        assert field(s, "relation_key") == "core.y"
        assert field(s, "kind") != "drop_table"

    summary = field(p, "summary")
    assert summary["additive"] == 1
    assert summary["safe"] == 0
    assert summary["destructive"] == 0
    assert field(p, "has_destructive") is False

    warnings = field(p, "warnings")
    msg = "drop_table changes are skipped when selecting"
    assert any(msg in w for w in warnings), warnings