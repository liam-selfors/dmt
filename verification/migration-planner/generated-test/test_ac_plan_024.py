# hotdocs-criterion: sha256:3cbb3a9f8dccf0c6dc4975bee8949dd17688afe6ec350d6b2323104729646c8f
"""AC-PLAN-024: rebuilds that are not pure check widenings stay destructive.

Covers R-PLAN-016.
"""
import copy
import dataclasses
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


def _candidate_gen_dirs():
    here = Path(migration_planner.__file__).resolve()
    seen = []
    for p in here.parents:
        if p.name == "gen" and p not in seen:
            seen.append(p)
        g = p / "gen"
        if g.is_dir() and g not in seen:
            seen.append(g)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dependency_path(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    if path is None:
        if existing is not None:
            return existing
        pytest.fail("cannot locate dependency " + repr(slug))
    return load_module(str(path), module_name)


_CACHE = {}


def _deps():
    if not _CACHE:
        _CACHE["manifest_types"] = _dependency("manifest-types")
        _CACHE["dialect_core"] = _dependency("dialect-core")
    return _CACHE["manifest_types"], _CACHE["dialect_core"]


def _lake_dialect():
    _, dialect_core = _deps()

    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            caps = self.capabilities
            try:
                new_caps = dataclasses.replace(
                    caps, dialect="lake", constraint_names=False
                )
            except Exception:
                new_caps = copy.deepcopy(caps)
                new_caps.dialect = "lake"
                new_caps.constraint_names = False
            self.capabilities = new_caps

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    LakeDialect.name = "lake"
    return LakeDialect()


def _column(name, type_, accepted_values=None):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, checks, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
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
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest(project_name, nodes):
    manifest_types, _ = _deps()
    return manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _catalog():
    id_col = _column("id", "integer")
    id_col["meta"] = {"physical_type": "INTEGER"}
    kind_col = _column("kind", "string")
    kind_col["meta"] = {"physical_type": "VARCHAR"}
    node = _node(
        "table.core.t",
        "table",
        None,
        [id_col, kind_col],
        [
            {
                "name": "t_kind_check",
                "expression": "(kind IN ('a', 'b'))",
                "enforcement": "auto",
            }
        ],
        None,
    )
    return _manifest(None, [node])


def _desired(accepted_values, include_id=True, extra_checks=None):
    columns = []
    if include_id:
        columns.append(_column("id", "integer"))
    columns.append(_column("kind", "string", accepted_values))
    node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        columns,
        list(extra_checks or []),
        "models/t.yml",
    )
    return _manifest("shop", [node])


CASES = {
    "narrowed_to_a": lambda: _desired(["a"]),
    "replaced_b_with_c": lambda: _desired(["a", "c"]),
    "accepted_values_removed": lambda: _desired(None),
    "widened_but_id_dropped": lambda: _desired(["a", "b", "c"], include_id=False),
    "widened_with_new_check": lambda: _desired(
        ["a", "b", "c"],
        extra_checks=[
            {"name": "t_id_check", "expression": "id > 0", "enforcement": "auto"}
        ],
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_non_widening_rebuild_stays_destructive(case):
    manifest = CASES[case]()
    catalog = _catalog()
    dialect = _lake_dialect()

    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, (
        "expected a rebuild_table step for case "
        + repr(case)
        + "; step kinds: "
        + repr([field(s, "kind") for s in steps])
    )
    for s in rebuild_steps:
        assert field(s, "classification") == "destructive", (
            "case "
            + repr(case)
            + ": rebuild step classified "
            + repr(field(s, "classification"))
        )
    assert field(p, "has_destructive") is True