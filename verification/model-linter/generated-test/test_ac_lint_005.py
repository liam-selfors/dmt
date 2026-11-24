# hotdocs-criterion: sha256:193400ef90e0a768b4385162296a61b599782543e1a9e983c830d98c01400bb7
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
    gen = next(p for p in Path(model_linter.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


def _column(name, type_text="bigint", nullable=True, description=""):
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


def _node(unique_id, resource_type, name, columns, description="",
          primary_key=None, foreign_keys=None, indexes=None,
          source_name=None, original_file_path="models/wide.yml"):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": source_name,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _build_manifest():
    mt = _load_manifest_types()
    wide = _node(
        "entity.shop.wide",
        "entity",
        "wide",
        [
            _column("id", nullable=False),
            _column("a"),
            _column("b"),
            _column("c"),
        ],
        description="A wide table",
        primary_key={"name": "pk_wide", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[
            {
                "name": "fk_wide_ref",
                "columns": ["a", "b"],
                "ref_unique_id": "source.shop.raw.ref",
                "referenced_columns": ["a", "b"],
                "on_delete": "no_action",
                "on_update": "no_action",
                "cardinality": "many_to_one",
                "optional": False,
                "enforcement": "auto",
            }
        ],
        indexes=[{"name": "ix_wide_abc", "columns": ["a", "b", "c"], "unique": False}],
    )
    ref = _node(
        "source.shop.raw.ref",
        "source",
        "ref",
        [_column("a", description="a"), _column("b", description="b")],
        description="Referenced source",
        source_name="raw",
        original_file_path="models/sources.yml",
    )
    d = {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.wide": wide,
            "source.shop.raw.ref": ref,
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_lint_005_max_columns_column_descriptions_and_fk_index_prefix():
    manifest = _build_manifest()
    config = {"rules": {"max-columns": {"max": 3}, "require-description": {"columns": True}}}

    findings = model_linter.lint(manifest, config)
    findings = list(findings)

    wide_findings = [f for f in findings if field(f, "node") == "entity.shop.wide"]

    max_cols = [f for f in wide_findings if field(f, "rule") == "max-columns"]
    assert len(max_cols) == 1, findings
    assert field(max_cols[0], "column") is None
    assert field(max_cols[0], "severity") == "warn"

    desc = [f for f in wide_findings if field(f, "rule") == "require-description"]
    desc_columns = sorted(field(f, "column") for f in desc if field(f, "column") is not None)
    assert desc_columns == ["a", "b", "c", "id"], findings
    # the entity itself is described, so no entity-level description finding
    assert not [f for f in desc if field(f, "column") is None], findings

    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], findings