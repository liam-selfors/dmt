# hotdocs-criterion: sha256:41ccba42735f731901decab01b6e91373bcb8d82a807c0e78083bc8596083c10
import importlib.util
import sys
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            candidates.append(p)
        candidates.append(p / "gen")
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        candidates.append(p / "gen")
    for gen in candidates:
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("dependency not found: " + slug)


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def column(name, type_, *, meta=None, renamed_from=None):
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
        "meta": meta or {},
        "renamed_from": renamed_from,
    }


def node(unique_id, resource_type, package, columns, original_file_path):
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
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def manifest(manifest_types, project_name, nodes):
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def make_catalog(manifest_types):
    return manifest(manifest_types, None, [
        node(
            "table.core.t", "table", None,
            [column("CODE", "string(10)", meta={"physical_type": "VARCHAR(10)"})],
            None,
        ),
    ])


def make_manifest(manifest_types, col):
    return manifest(manifest_types, "shop", [
        node("entity.shop.t", "entity", "shop", [col], "models/t.yml"),
    ])


def make_dialect(dialect_core):
    class RecordingDialect(dialect_core.BaseDialect):
        def alter_column_type(self, n, c, *, old=None):
            self.calls.append((c.name, None if old is None else (old.name, old.type)))
            return super().alter_column_type(n, c, old=old)

    d = RecordingDialect()
    d.calls = []
    return d


def test_ac_plan_026_alter_column_type_gets_catalog_column_as_old():
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")
    dialect = make_dialect(dialect_core)

    desired = make_manifest(manifest_types, column("code", "string(20)"))
    p = migration_planner.plan(desired, make_catalog(manifest_types), dialect)

    assert dialect.calls == [("code", ("CODE", "string(10)"))]
    kinds = [field(s, "kind") for s in field(p, "steps")]
    assert "rebuild_table" not in kinds

    dialect.calls.clear()
    desired2 = make_manifest(
        manifest_types, column("label", "string(20)", renamed_from="code")
    )
    migration_planner.plan(desired2, make_catalog(manifest_types), dialect)

    assert dialect.calls == [("label", ("CODE", "string(10)"))]