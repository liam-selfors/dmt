# hotdocs-criterion: sha256:2451c57006c56b30c14529c6c1de7c71f7d5ef4701a41c6f84167296d933acac
"""AC-LINT-005: max-columns and column-level require-description fire; an FK
whose columns are a leading prefix of an index produces no fk-index finding."""

import importlib.util
import os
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
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text="bigint", nullable=False, description=""):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, name, description, columns, primary_key, foreign_keys, indexes):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest(mt):
    parent = _node(
        "entity.shop.parent",
        "parent",
        "Parent table",
        [_column("pa"), _column("pb")],
        {"name": "pk_parent", "columns": ["pa", "pb"], "enforcement": "auto"},
        [],
        [],
    )
    wide = _node(
        "entity.shop.wide",
        "wide",
        "A wide table",
        [_column("id"), _column("a"), _column("b"), _column("c")],
        {"name": "pk_wide", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_wide_parent",
                "columns": ["a", "b"],
                "ref_unique_id": "entity.shop.parent",
                "referenced_columns": ["pa", "pb"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        [{"name": "ix_wide_abc", "columns": ["a", "b", "c"], "unique": False}],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.parent": parent,
            "entity.shop.wide": wide,
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_lint_005_max_columns_column_descriptions_and_no_fk_index():
    mt = _manifest_types()
    manifest = _build_manifest(mt)
    config = {
        "rules": {
            "max-columns": {"max": 3},
            "require-description": {"columns": True},
        }
    }

    findings = model_linter.lint(manifest, config)
    assert isinstance(findings, list)

    wide_findings = [
        f for f in findings if field(f, "node") == "entity.shop.wide"
    ]

    max_cols = [f for f in wide_findings if field(f, "rule") == "max-columns"]
    assert len(max_cols) >= 1, findings
    for f in max_cols:
        assert field(f, "column") is None

    desc_cols = [
        field(f, "column")
        for f in wide_findings
        if field(f, "rule") == "require-description"
        and field(f, "column") is not None
    ]
    assert sorted(desc_cols) == sorted(["id", "a", "b", "c"]), findings

    fk_index = [f for f in wide_findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], fk_index