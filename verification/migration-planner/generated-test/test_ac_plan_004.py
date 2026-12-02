# hotdocs-criterion: sha256:e3f0bcbb08be657e388f6830fafbf776c96a50a67aca4d7cd9d251b9e26c4c38
import copy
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
    dirs = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
        dirs.append(p / "gen")
    for p in [Path(os.getcwd())] + list(Path(os.getcwd()).resolve().parents):
        dirs.append(p / "gen")
    for entry in sys.path:
        try:
            ep = Path(entry).resolve()
        except Exception:
            continue
        if ep.name == "gen":
            dirs.append(ep)
        for p in ep.parents:
            if p.name == "gen":
                dirs.append(p)
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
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
    raise RuntimeError("cannot locate dependency " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def _column(name, type_text, nullable):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(name, other):
    uid = "entity.shop." + name
    return {
        "unique_id": uid, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [_column("id", "bigint", False), _column(other + "_id", "bigint", True)],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [{
            "name": "fk_" + name + "_" + other, "columns": [other + "_id"],
            "ref_unique_id": "entity.shop." + other, "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": True, "enforcement": "auto",
        }],
        "checks": [], "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(mt):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.a": _entity("a", "b"), "entity.shop.b": _entity("b", "a")},
    })


def _catalog(mt):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def _sql_text(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return "\n".join(sql)
    return sql or ""


def _set(obj, name, value):
    if isinstance(obj, dict):
        obj[name] = value
    else:
        setattr(obj, name, value)


def _lite_dialect(dc):
    class LiteDialect(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lite"
            caps = copy.deepcopy(self.capabilities)
            _set(caps, "dialect", "lite")
            alter_add = dict(field(caps, "alter_add"))
            alter_add["foreign_key"] = False
            _set(caps, "alter_add", alter_add)
            self.capabilities = caps

        def add_constraint(self, n, kind, k, m):
            if kind == "foreign_key" and not field(self.capabilities, "alter_add")["foreign_key"]:
                raise dc.UnsupportedOperation(
                    "lite cannot add a foreign key to an existing table")
            return super().add_constraint(n, kind, k, m)

    return LiteDialect()


def test_cyclic_foreign_keys_deferred_to_add_constraint():
    dc = _load_dep("dialect-core")
    mt = _load_dep("manifest-types")
    p = migration_planner.plan(_manifest(mt), _catalog(mt), dc.BaseDialect())
    steps = list(field(p, "steps"))

    create_steps = [s for s in steps if field(s, "phase") == "create_table"]
    created_ids = {field(s, "unique_id") for s in create_steps}
    assert "entity.shop.a" in created_ids
    assert "entity.shop.b" in created_ids
    for s in create_steps:
        sql = _sql_text(s).upper()
        assert "FOREIGN KEY" not in sql
        assert "FK_A_B" not in sql
        assert "FK_B_A" not in sql

    add_steps = [s for s in steps if field(s, "phase") == "add_constraint"]
    add_sql = "\n".join(_sql_text(s) for s in add_steps)
    assert "fk_a_b" in add_sql.lower()
    assert "fk_b_a" in add_sql.lower()
    assert "FOREIGN KEY" in add_sql.upper()

    last_create = max(field(s, "index") for s in create_steps)
    first_fk_add = min(
        field(s, "index") for s in add_steps
        if "fk_a_b" in _sql_text(s).lower() or "fk_b_a" in _sql_text(s).lower()
    )
    assert last_create < first_fk_add


def test_cyclic_foreign_key_unsupported_raises_plan_error():
    dc = _load_dep("dialect-core")
    mt = _load_dep("manifest-types")
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(_manifest(mt), _catalog(mt), _lite_dialect(dc))
    message = str(excinfo.value)
    assert "foreign key cycle" in message
    assert "enforcement: test" in message