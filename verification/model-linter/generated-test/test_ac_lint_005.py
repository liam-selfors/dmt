import importlib.util
import os
import sys

import model_linter


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    path = os.path.abspath(model_linter.__file__)
    cur = os.path.dirname(path)
    while True:
        if os.path.basename(cur) == "gen":
            return os.path.dirname(cur)
        parent = os.path.dirname(cur)
        if parent == cur:
            raise RuntimeError("no 'gen' directory above model_linter")
        cur = parent


def _load_manifest_types():
    root = _tool_root()
    base = os.path.join(root, "gen", "manifest-types")
    flat = os.path.join(base, "manifest_types.py")
    pkg = os.path.join(base, "manifest_types", "__init__.py")
    path = flat if os.path.exists(flat) else pkg
    module_name = "manifest_types"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _column(name, type_="bigint", description=""):
    return {
        "name": name,
        "type": type_,
        "nullable": name != "id",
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
          source_name=None, path="models/wide.yml"):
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
        "original_file_path": path,
    }


def _build_manifest():
    mt = _load_manifest_types()
    source_id = "source.shop.raw.ref_t"
    wide = _node(
        "entity.shop.wide",
        "entity",
        "wide",
        [_column("id"), _column("a"), _column("b"), _column("c")],
        description="A wide entity",
        primary_key={"name": "pk_wide", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_wide_ref",
            "columns": ["a", "b"],
            "ref_unique_id": source_id,
            "referenced_columns": ["a", "b"],
            "on_delete": "no_action",
            "on_update": "no_action",
            "cardinality": "many_to_one",
            "optional": False,
            "enforcement": "auto",
        }],
        indexes=[{"name": "ix_wide_abc", "columns": ["a", "b", "c"], "unique": False}],
    )
    src = _node(
        source_id,
        "source",
        "ref_t",
        [_column("a"), _column("b")],
        description="Referenced source",
        primary_key={"name": "pk_ref_t", "columns": ["a", "b"], "enforcement": "auto"},
        source_name="raw",
        path="models/sources.yml",
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {wide["unique_id"]: wide, src["unique_id"]: src},
    }
    return mt.manifest_from_dict(d)


def test_ac_lint_005_max_columns_column_descriptions_and_fk_index_prefix():
    manifest = _build_manifest()
    config = {"rules": {"max-columns": {"max": 3},
                        "require-description": {"columns": True}}}

    findings = model_linter.lint(manifest, config)
    findings = list(findings)

    max_cols = [f for f in findings if field(f, "rule") == "max-columns"]
    assert len(max_cols) == 1, findings
    assert field(max_cols[0], "node") == "entity.shop.wide"

    desc = [f for f in findings
            if field(f, "rule") == "require-description"
            and field(f, "node") == "entity.shop.wide"]
    desc_columns = [field(f, "column") for f in desc]
    assert sorted(c for c in desc_columns if c is not None) == ["a", "b", "c", "id"], findings
    # each column reported exactly once, and the (described) entity itself not reported
    assert len(desc) == 4, findings
    assert None not in desc_columns, findings

    fk_index = [f for f in findings if field(f, "rule") == "fk-index"]
    assert fk_index == [], findings