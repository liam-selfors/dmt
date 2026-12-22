# hotdocs-criterion: sha256:f0f23c86c78c731cc81a32d8e92c2f920d73b24d4e2e88d330971fa5b6016fa9
import importlib.util
import sys
from pathlib import Path

import model_linter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(
        p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen"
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


def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
        "nullable": name != "id",
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _build_manifest():
    mt = _load_manifest_types()
    wide = {
        "unique_id": "entity.shop.wide",
        "resource_type": "entity",
        "package": "shop",
        "name": "wide",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "A wide table",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            _column("id", "bigint"),
            _column("a", "bigint"),
            _column("b", "bigint"),
            _column("c", "bigint"),
        ],
        "primary_key": {"name": "pk_wide", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [
            {
                "name": "fk_wide_ab",
                "columns": ["a", "b"],
                "ref_unique_id": "source.shop.raw.pairs",
                "referenced_columns": ["x", "y"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        "checks": [],
        "indexes": [
            {"name": "ix_wide_abc", "columns": ["a", "b", "c"], "unique": False}
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/wide.yml",
    }
    pairs = {
        "unique_id": "source.shop.raw.pairs",
        "resource_type": "source",
        "package": "shop",
        "name": "pairs",
        "database": None,
        "schema": "raw",
        "source_name": "raw",
        "description": "Pairs source",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("x", "bigint"), _column("y", "bigint")],
        "primary_key": {"name": "pk_pairs", "columns": ["x", "y"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/sources.yml",
    }
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": mt.dmt_version(),
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.wide": wide,
            "source.shop.raw.pairs": pairs,
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_lint_005_max_columns_column_descriptions_no_fk_index():
    manifest = _build_manifest()
    config = {
        "rules": {
            "max-columns": {"max": 3},
            "require-description": {"columns": True},
        }
    }
    findings = model_linter.lint(manifest, config)

    max_cols = [
        f for f in findings
        if field(f, "rule") == "max-columns"
        and field(f, "node") == "entity.shop.wide"
    ]
    assert len(max_cols) == 1, findings
    assert field(max_cols[0], "column") is None

    col_desc = [
        f for f in findings
        if field(f, "rule") == "require-description"
        and field(f, "node") == "entity.shop.wide"
        and field(f, "column") is not None
    ]
    assert sorted(field(f, "column") for f in col_desc) == sorted(["id", "a", "b", "c"]), findings

    entity_desc = [
        f for f in findings
        if field(f, "rule") == "require-description"
        and field(f, "node") == "entity.shop.wide"
        and field(f, "column") is None
    ]
    assert entity_desc == [], findings

    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], findings