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
            return None
        cur = parent


def _load_manifest_types():
    root = _tool_root()
    candidates = []
    if root is not None:
        candidates.append(os.path.join(root, "gen", "manifest-types", "manifest_types.py"))
        candidates.append(os.path.join(root, "gen", "manifest-types", "manifest_types", "__init__.py"))
    for path in candidates:
        if os.path.isfile(path):
            module_name = "manifest_types"
            if module_name in sys.modules:
                return sys.modules[module_name]
            spec = importlib.util.spec_from_file_location(module_name, path)
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("manifest_types module not found under tool root")


def _column(name):
    return {
        "name": name, "type": "bigint", "nullable": True, "default": None,
        "identity": False, "description": "a column", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(name):
    return {
        "unique_id": "entity.shop.%s" % name, "resource_type": "entity",
        "package": "shop", "name": name, "database": None, "schema": "core",
        "source_name": None, "description": "entity %s" % name,
        "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("BadCol")], "primary_key": None,
        "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/%s.yml" % name,
    }


def _manifest():
    mt = _load_manifest_types()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.b": _entity("b"),
            "entity.shop.a": _entity("a"),
        },
    }
    return mt.manifest_from_dict(d)


def test_findings_sorted_by_node_then_column_none_first_then_rule():
    manifest = _manifest()
    findings = model_linter.lint(manifest)
    got = [
        (field(f, "node"), field(f, "column"), field(f, "rule"))
        for f in findings
    ]
    expected = [
        ("entity.shop.a", None, "require-primary-key"),
        ("entity.shop.a", "BadCol", "naming-convention"),
        ("entity.shop.b", None, "require-primary-key"),
        ("entity.shop.b", "BadCol", "naming-convention"),
    ]
    assert got == expected