# hotdocs-criterion: sha256:8a14757e64c8b318450679a80ba2eeef31648eb4954817a7cfcb9568e19ed809
import copy
import dataclasses
import importlib.util
import os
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


def _candidate_gen_dirs():
    seen = []
    starts = []
    mp_file = getattr(migration_planner, "__file__", None)
    if mp_file:
        starts.append(Path(mp_file).resolve())
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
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


def _load_dep(slug, required_attrs):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and all(hasattr(existing, a) for a in required_attrs):
        return existing
    for mod in list(sys.modules.values()):
        try:
            if mod is not None and all(hasattr(mod, a) for a in required_attrs):
                return mod
        except Exception:
            continue
    path = _dep_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _deps():
    manifest_types = _load_dep(
        "manifest-types", ["manifest_from_dict", "new_metadata", "relation_key"]
    )
    dialect_core = _load_dep(
        "dialect-core", ["BaseDialect", "UnsupportedOperation", "resolve_enforcement"]
    )
    return manifest_types, dialect_core


def _make_lake_dialect(dialect_core):
    unsupported = dialect_core.UnsupportedOperation

    class LakeDialect(dialect_core.BaseDialect):
        name = "lake"

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                copy.deepcopy(self.capabilities), dialect="lake", constraint_names=False
            )

        def drop_constraint(self, n, kind, name):
            raise unsupported("drop_constraint is not supported on lake")

    return LakeDialect()


def _column(name, type_, *, accepted_values=None, meta=None):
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
        "meta": meta or {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, checks, description, path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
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
        "original_file_path": path,
    }


def _manifest(manifest_types, project_name, nodes):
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


ENTITY_ID = "entity.lakeproj.t"
TABLE_ID = "table.core.t"


def _catalog(manifest_types):
    node = _node(
        TABLE_ID,
        "table",
        None,
        [
            _column("id", "integer", meta={"physical_type": "INTEGER"}),
            _column("kind", "string", meta={"physical_type": "VARCHAR"}),
        ],
        [{"name": "t_kind_check", "expression": "(kind IN ('a', 'b'))", "enforcement": "auto"}],
        "",
        None,
    )
    return _manifest(manifest_types, None, [node])


def _desired(manifest_types, extra=False):
    columns = [
        _column("id", "integer"),
        _column("kind", "string", accepted_values=["a", "b", "c"]),
    ]
    description = ""
    if extra:
        columns.append(_column("note", "string"))
        description = "The t table"
    node = _node(ENTITY_ID, "entity", "lakeproj", columns, [], description, "models/t.yml")
    return _manifest(manifest_types, "lakeproj", [node])


def _nodes(m):
    return field(m, "nodes")


def test_ac_plan_023_widening_rebuild_without_drop_constraint_is_safe():
    manifest_types, dialect_core = _deps()
    dialect = _make_lake_dialect(dialect_core)
    manifest = _desired(manifest_types)
    catalog = _catalog(manifest_types)

    p = migration_planner.plan(manifest, catalog, dialect)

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
    modes = enforcement[ENTITY_ID]
    dialect.bind(manifest)
    expected_sql = dialect.rebuild_table(
        _nodes(catalog)[TABLE_ID], _nodes(manifest)[ENTITY_ID], modes
    )
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    warnings_text = "\n".join(str(w) for w in field(p, "warnings"))
    assert "core.t" in warnings_text
    assert "drop_constraint not supported on lake" in warnings_text


def test_ac_plan_023_rebuild_with_added_column_and_comment_is_safe():
    manifest_types, dialect_core = _deps()
    dialect = _make_lake_dialect(dialect_core)
    manifest = _desired(manifest_types, extra=True)
    catalog = _catalog(manifest_types)

    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    rebuild_steps = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild_steps, "expected rebuild steps"
    for step in rebuild_steps:
        assert field(step, "classification") == "safe"

    assert field(p, "has_destructive") is False