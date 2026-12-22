# hotdocs-criterion: sha256:aac8023292d8e147748a43f91dc76993481e1290f03929511248d0aff9bc2de7
import dataclasses
import importlib.util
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


def _gen_candidates():
    out = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                out.append(p)
                break
    except Exception:
        pass
    out.append(Path.cwd() / "gen")
    for entry in sys.path:
        try:
            out.append(Path(entry).resolve() / "gen")
        except Exception:
            pass
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot locate dependency " + repr(slug))


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    module = load_module(str(_dep_path(slug)), module_name)
    _CACHE[slug] = module
    return module


def _lake_dialect_class():
    if "lake" in _CACHE:
        return _CACHE["lake"]
    dialect_core = _dep("dialect-core")

    class LakeDialect(dialect_core.BaseDialect):
        name = "lake"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", constraint_names=False
            )

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    _CACHE["lake"] = LakeDialect
    return LakeDialect


def _catalog(dialect):
    rows = {
        "tables": [{"table_schema": "core", "table_name": "t", "comment": None}],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "kind",
                "ordinal_position": 2,
                "data_type": "VARCHAR",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [
            {
                "table_schema": "core",
                "table_name": "t",
                "constraint_name": "t_kind_check",
                "check_clause": "(kind IN ('a', 'b'))",
            }
        ],
        "indexes": [],
    }
    return dialect.build_catalog(rows)


def _manifest(accepted_values, include_id=True, extra_checks=None):
    mt = _dep("manifest-types")
    columns = []
    if include_id:
        columns.append(mt.Column(name="id", type="integer"))
    columns.append(
        mt.Column(name="kind", type="string", accepted_values=accepted_values)
    )
    checks = []
    for name, expr in extra_checks or []:
        checks.append(mt.Check(name=name, expression=expr))
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns,
        checks=checks,
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


CASES = {
    "narrowed_to_a": lambda: _manifest(["a"]),
    "a_and_c": lambda: _manifest(["a", "c"]),
    "check_only_dropped": lambda: _manifest(None),
    "widened_with_id_dropped": lambda: _manifest(["a", "b", "c"], include_id=False),
    "widened_with_new_check": lambda: _manifest(
        ["a", "b", "c"], extra_checks=[("t_id_check", "id > 0")]
    ),
}


@pytest.mark.parametrize("case", sorted(CASES))
def test_ac_plan_024_rebuild_not_qualifying_stays_destructive(case):
    LakeDialect = _lake_dialect_class()
    manifest = CASES[case]()
    catalog = _catalog(LakeDialect())
    p = migration_planner.plan(manifest, catalog, LakeDialect())

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, (
        "expected a rebuild_table step for case " + repr(case) + ", got kinds "
        + repr([field(s, "kind") for s in steps])
    )
    for s in rebuild_steps:
        assert field(s, "classification") == "destructive", (
            "case " + repr(case) + ": rebuild step classified "
            + repr(field(s, "classification"))
        )
    assert field(p, "has_destructive") is True