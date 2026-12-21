# hotdocs-criterion: sha256:90767ead0e4f4ae13d9dc43d50b6a81c4dd27d77e401bdcbe591457ae9c9542c
"""AC-LINT-005: max-columns, column-level require-description, and an
fk-index exemption via an index whose leading prefix matches the FK."""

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


def _manifest_types():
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


def _column(name, type_text, nullable=True):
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


def _build_manifest():
    mt = _manifest_types()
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
            _column("id", "bigint", nullable=False),
            _column("a", "bigint"),
            _column("b", "bigint"),
            _column("c", "bigint"),
        ],
        "primary_key": {"name": "pk_wide", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [
            {
                "name": "fk_wide_parent",
                "columns": ["a", "b"],
                "ref_unique_id": "source.shop.raw.parent",
                "referenced_columns": ["a", "b"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        "checks": [],
        "indexes": [
            {"name": "ix_wide_a_b_c", "columns": ["a", "b", "c"], "unique": False}
        ],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/wide.yml",
    }
    parent = {
        "unique_id": "source.shop.raw.parent",
        "resource_type": "source",
        "package": "shop",
        "name": "parent",
        "database": None,
        "schema": "raw",
        "source_name": "raw",
        "description": "Parent source",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("a", "bigint"), _column("b", "bigint")],
        "primary_key": None,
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
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.wide": wide,
            "source.shop.raw.parent": parent,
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
    wide = [f for f in findings if field(f, "node") == "entity.shop.wide"]

    max_cols = [f for f in wide if field(f, "rule") == "max-columns"]
    assert len(max_cols) == 1, findings
    assert field(max_cols[0], "column") is None

    desc = [f for f in wide if field(f, "rule") == "require-description"]
    desc_columns = [field(f, "column") for f in desc]
    assert sorted(desc_columns) == sorted(["id", "a", "b", "c"]), findings
    assert len(desc) == 4, findings

    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], findings