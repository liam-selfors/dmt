# hotdocs-criterion: sha256:634022a86f12549ae333b666b7acccda1d58f6040710c37f88c246a8671f9fa0
"""AC-PLAN-023 (R-PLAN-016): a rebuild that only widens an accepted-values
check (because the dialect cannot drop the old constraint) is classified safe."""

import dataclasses
import importlib.util
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            return p
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        return cwd_gen
    raise AssertionError("cannot locate gen directory for dependencies")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


_CACHE = {}


def _deps():
    if not _CACHE:
        _CACHE["dialect_core"] = _dependency("dialect-core")
        _CACHE["manifest_types"] = _dependency("manifest-types")
    return _CACHE["dialect_core"], _CACHE["manifest_types"]


def _lake_dialect_class():
    if "lake_cls" in _CACHE:
        return _CACHE["lake_cls"]
    dialect_core, _ = _deps()

    class LakeDialect(dialect_core.BaseDialect):
        name = "lake"
        variant = None

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            try:
                self.name = "lake"
            except AttributeError:
                pass
            try:
                self.variant = None
            except AttributeError:
                pass
            self.capabilities = dataclasses.replace(
                self.capabilities, constraint_names=False, dialect="lake"
            )

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    _CACHE["lake_cls"] = LakeDialect
    return LakeDialect


def _make_dialect():
    return _lake_dialect_class()()


DEFAULTS = {"enforcement": "auto", "strict_constraints": False}


def _column(name, type_, physical=None, accepted_values=None, description=""):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name, "type": type_, "nullable": True, "default": None,
        "identity": False, "description": description, "classification": None,
        "tags": [], "accepted_values": accepted_values, "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, checks, description,
          original_file_path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "core", "source_name": None,
        "description": description, "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": checks, "indexes": [], "physical": {},
        "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _catalog():
    _, manifest_types = _deps()
    node = _node(
        "table.core.t", "table", None,
        [_column("id", "integer", "INTEGER"), _column("kind", "string", "VARCHAR")],
        [{"name": "t_kind_check", "expression": "(kind IN ('a', 'b'))",
          "enforcement": "auto"}],
        "", None,
    )
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": dict(DEFAULTS), "nodes": {"table.core.t": node},
    })


def _manifest(with_note=False):
    _, manifest_types = _deps()
    columns = [
        _column("id", "integer"),
        _column("kind", "string", accepted_values=["a", "b", "c"]),
    ]
    description = ""
    if with_note:
        columns.append(_column("note", "string"))
        description = "the t table"
    node = _node("entity.shop.t", "entity", "shop", columns, [], description,
                 "models/t.yml")
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": dict(DEFAULTS), "nodes": {"entity.shop.t": node},
    })


def test_widening_rebuild_is_safe():
    manifest = _manifest()
    catalog = _catalog()
    p = migration_planner.plan(manifest, catalog, _make_dialect())

    steps = list(field(p, "steps"))
    assert steps, "expected rebuild steps"
    for step in steps:
        assert field(step, "kind") == "rebuild_table"
        assert field(step, "classification") == "safe"
    assert field(p, "has_destructive") is False

    summary = field(p, "summary")
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 0

    enforcement = field(p, "enforcement")
    modes = enforcement["entity.shop.t"]
    expected_dialect = _make_dialect()
    expected_dialect.bind(manifest)
    expected_sql = expected_dialect.rebuild_table(
        field(catalog, "nodes")["table.core.t"],
        field(manifest, "nodes")["entity.shop.t"],
        modes,
    )
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    warnings = [str(w) for w in field(p, "warnings")]
    joined = "\n".join(warnings)
    assert "core.t" in joined
    assert "drop_constraint not supported on lake" in joined


def test_widening_rebuild_with_new_column_and_comment_is_safe():
    manifest = _manifest(with_note=True)
    catalog = _catalog()
    p = migration_planner.plan(manifest, catalog, _make_dialect())

    rebuild_steps = [
        s for s in field(p, "steps") if field(s, "kind") == "rebuild_table"
    ]
    assert rebuild_steps, "expected rebuild_table steps"
    for step in rebuild_steps:
        assert field(step, "classification") == "safe"
    assert field(p, "has_destructive") is False