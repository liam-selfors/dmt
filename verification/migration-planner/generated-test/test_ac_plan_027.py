# hotdocs-criterion: sha256:fc9b1881f80caa9baef9d2e61df501cd365b9762b4d65e92133422ea899ed8aa
import importlib.util
import sys
import types
from pathlib import Path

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


def _candidate_files(slug):
    module_name = slug.replace("-", "_")
    roots = []
    starts = [Path(migration_planner.__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen":
                roots.append(p / slug)
            roots.append(p / "gen" / slug)
    out = []
    for base in roots:
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


def _dep(slug, attr):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    found = None
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, attr):
        found = existing
    if found is None:
        for value in vars(migration_planner).values():
            if isinstance(value, types.ModuleType) and hasattr(value, attr):
                found = value
                break
    if found is None:
        files = _candidate_files(slug)
        assert files, "cannot locate dependency " + slug
        found = load_module(str(files[0]), module_name)
    _CACHE[slug] = found
    return found


def _dialect():
    dialect_core = _dep("dialect-core", "BaseDialect")

    class IndexOnDialect(dialect_core.BaseDialect):
        def drop_index(self, n, name):
            return ["DROP INDEX " + name + " ON " + self.relation(n)]

    return IndexOnDialect()


def _column(name, type_):
    return {
        "name": name,
        "type": type_,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, indexes, renamed_from, path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id", "integer"), _column("code", "integer")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": indexes,
        "physical": {},
        "grants": [],
        "renamed_from": renamed_from,
        "original_file_path": path,
    }


def _manifest(project_name, nodes):
    manifest_types = _dep("manifest-types", "manifest_from_dict")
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
    node = _node(
        "table.core.old_t",
        "table",
        None,
        "old_t",
        [{"name": "ix_t", "columns": ["id"], "unique": False}],
        None,
        None,
    )
    return _manifest(None, [node])


def _desired(indexes):
    node = _node(
        "entity.shop.t",
        "entity",
        "shop",
        "t",
        indexes,
        "old_t",
        "models/t.yml",
    )
    return _manifest("shop", [node])


def _steps(p):
    return list(field(p, "steps"))


def test_replaced_index_dropped_before_rename_and_recreated():
    manifest = _desired([{"name": "ix_t", "columns": ["code"], "unique": False}])
    p = migration_planner.plan(manifest, _catalog(), _dialect())
    steps = _steps(p)
    kinds = [field(s, "kind") for s in steps]

    positions = [
        i for i, s in enumerate(steps)
        if field(s, "kind") in ("drop_index", "rename_table", "add_index")
    ]
    relevant = [steps[i] for i in positions]
    assert [field(s, "kind") for s in relevant] == ["drop_index", "rename_table", "add_index"], kinds

    drop, rename, add = relevant
    assert field(drop, "phase") == "drop_constraint"
    assert field(drop, "sql") == "DROP INDEX ix_t ON core.old_t"
    assert field(rename, "phase") == "rename"
    assert field(add, "phase") == "index"
    assert positions[0] < positions[1] < positions[2]


def test_unreplaced_index_dropped_after_rename_under_new_name():
    manifest = _desired([])
    p = migration_planner.plan(manifest, _catalog(), _dialect())
    steps = _steps(p)
    kinds = [field(s, "kind") for s in steps]

    drop_pos = [i for i, s in enumerate(steps) if field(s, "kind") == "drop_index"]
    assert len(drop_pos) == 1, kinds
    drop = steps[drop_pos[0]]
    assert field(drop, "phase") == "drop"
    assert field(drop, "sql") == "DROP INDEX ix_t ON core.t"

    renames = [i for i, s in enumerate(steps) if field(s, "kind") == "rename_table"]
    assert len(renames) == 1, kinds
    assert renames[0] < drop_pos[0]