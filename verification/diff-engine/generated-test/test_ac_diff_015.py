# hotdocs-criterion: sha256:65cfa30c9e2cdb51b91cefe247a0329fc0436dafa474b0678b8efa2a1828f977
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


METADATA = {
    "dmt_schema_version": 1,
    "dmt_version": "0.1.0a1",
    "generated_at": "2026-11-16T10:00:00Z",
    "invocation_id": "test",
}


def _node(unique_id, resource_type, package, checks, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "dim_date",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(project_name, nodes):
    return {
        "metadata": dict(METADATA),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


QUARTER_EXPR = "quarter IN (1, 2, 3, 4)"
LABEL_EXPR = "label <> 'say \"hi\"'"
CAT_QUARTER_EXPR = "(\"quarter\" IN (1, 2, 3, 4))"
CAT_LABEL_EXPR = "(label <> 'say hi')"


def test_ac_diff_015_double_quotes_inside_string_literal_are_kept():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    uid = "entity.shop.dim_date"
    desired_checks = [
        {"name": "ck_dim_date_quarter", "expression": QUARTER_EXPR, "enforcement": "native"},
        {"name": "ck_dim_date_label", "expression": LABEL_EXPR, "enforcement": "native"},
    ]
    entity = _node(uid, "entity", "shop", desired_checks, "models/dim_date.yml")
    manifest = manifest_types.manifest_from_dict(_manifest("shop", [entity]))

    catalog_checks = [
        {"name": "dim_date_quarter_check", "expression": CAT_QUARTER_EXPR, "enforcement": "auto"},
        {"name": "dim_date_label_check", "expression": CAT_LABEL_EXPR, "enforcement": "auto"},
    ]
    table = _node("table.core.dim_date", "table", None, catalog_checks, None)
    catalog = manifest_types.manifest_from_dict(_manifest(None, [table]))

    dialect = dialect_core.BaseDialect()
    dialect.capabilities = dataclasses.replace(dialect.capabilities, constraint_names=False)
    assert dialect.capabilities.constraint_names is False

    modes = {uid: {"ck_dim_date_quarter": "native", "ck_dim_date_label": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    constraint_changes = [
        c for c in changes if field(c, "kind") in ("add_constraint", "drop_constraint")
    ]

    def mentions_quarter(c):
        detail = field(c, "detail") or {}
        texts = [
            str(field(c, "constraint")),
            str(detail.get("name")),
            str(detail.get("expression")),
        ]
        return any("quarter" in t for t in texts)

    # The quarter check is equivalent: no change for it.
    assert not any(mentions_quarter(c) for c in constraint_changes), constraint_changes

    adds = [c for c in constraint_changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in constraint_changes if field(c, "kind") == "drop_constraint"]

    assert len(adds) == 1, constraint_changes
    add = adds[0]
    add_detail = field(add, "detail")
    assert add_detail.get("expression") == LABEL_EXPR
    assert add_detail.get("mode") == "native"
    assert field(add, "classification") == "additive"

    assert len(drops) == 1, constraint_changes
    drop = drops[0]
    drop_detail = field(drop, "detail")
    assert drop_detail.get("name") == "dim_date_label_check"
    assert drop_detail.get("expression") == CAT_LABEL_EXPR
    assert field(drop, "classification") == "safe"