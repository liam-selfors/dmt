# hotdocs-criterion: sha256:928678e22525cb616016ca434007adcdee791554b0403b49c0651c808684369a
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_CACHE = {}


def _gen_dir():
    if "gen" in _CACHE:
        return _CACHE["gen"]
    candidates = []
    try:
        candidates.extend(Path(migration_planner.__file__).resolve().parents)
    except Exception:
        pass
    cwd = Path.cwd().resolve()
    candidates.extend([cwd] + list(cwd.parents))
    found = None
    for p in candidates:
        if p.name == "gen" and p.is_dir():
            found = p
            break
        if (p / "gen").is_dir() and (p / "gen" / "manifest-types").is_dir():
            found = p / "gen"
            break
    _CACHE["gen"] = found
    return found


def _repo_root():
    gen = _gen_dir()
    return str(gen.parent) if gen is not None else None


def load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    gen = _gen_dir()
    if gen is None:
        pytest.fail("cannot locate gen directory for dependency " + slug)
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        pytest.fail("dependency not found: " + str(path))
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                module = existing
        except Exception:
            module = None
    if module is None:
        module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def make_node(name, physical=None, checks=None):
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
        "columns": [
            {"name": "id", "type": "integer", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": physical or {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def make_manifest(nodes, project_name="shop"):
    manifest_types = load_dep("manifest-types")
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def empty_catalog():
    return make_manifest([], project_name=None)


def error_messages(exc):
    try:
        msgs = list(field(exc, "messages"))
    except Exception:
        msgs = []
    if not msgs:
        msgs = str(exc).split("\n")
    return [str(m) for m in msgs]


def test_physical_option_error_prefixed_with_unique_id():
    dialect_core = load_dep("dialect-core")
    dialect = dialect_core.BaseDialect()
    assert dialect.name == "ansi"
    manifest = make_manifest([make_node("u", physical={"ansi": {"x": 1}})])
    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(manifest, empty_catalog(), dialect, repo_root=_repo_root())
    msgs = error_messages(info.value)
    assert any(
        m.startswith("entity.shop.u") and "unknown physical option x" in m for m in msgs
    ), msgs
    assert str(info.value).startswith("entity.shop.u")
    assert "unknown physical option x" in str(info.value)


def test_strict_enforcement_error_raises_plan_error():
    dialect_core = load_dep("dialect-core")
    dialect = dialect_core.BaseDialect()
    node = make_node(
        "u",
        checks=[{"name": "ck_u_1", "expression": "id >= 0", "enforcement": "test"}],
    )
    manifest = make_manifest([node])
    with pytest.raises(migration_planner.PlanError) as info:
        migration_planner.plan(
            manifest, empty_catalog(), dialect, strict=True, repo_root=_repo_root()
        )
    msgs = error_messages(info.value)
    assert "strict_constraints" in str(info.value)
    assert any("strict_constraints" in m and m.startswith("entity.shop.u") for m in msgs), msgs