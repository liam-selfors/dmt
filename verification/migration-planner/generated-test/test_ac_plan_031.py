# hotdocs-criterion: sha256:6cdd1c5f21425be9a9d97dadcbc27cd35164b8558274c9f74b4bd84ac5805814
import importlib.util
import inspect
import json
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


def gen_dir():
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        if (p / "gen").is_dir():
            return p / "gen"
    return Path.cwd() / "gen"


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, module_name)


def duckdb_dialect():
    registry_dir = gen_dir() / "dialect-registry"
    if registry_dir.is_dir():
        try:
            reg = load_dep("dialect-registry")
        except Exception:
            reg = None
        if reg is not None:
            for fname in ("get_dialect", "dialect_for", "load_dialect", "make_dialect", "get"):
                fn = getattr(reg, fname, None)
                if callable(fn):
                    try:
                        d = fn("duckdb")
                    except Exception:
                        continue
                    if d is not None and getattr(d, "name", None) == "duckdb":
                        return d
    mod = load_dep("dialect-duckdb")
    for fname in ("dialect", "get_dialect", "make_dialect"):
        fn = getattr(mod, fname, None)
        if callable(fn) and not inspect.isclass(fn):
            try:
                d = fn()
                if getattr(d, "name", None) == "duckdb":
                    return d
            except Exception:
                pass
    for _, obj in list(vars(mod).items()):
        if inspect.isclass(obj) and hasattr(obj, "rebuild_table") and hasattr(obj, "add_column"):
            try:
                d = obj()
            except Exception:
                continue
            if getattr(d, "name", None) == "duckdb":
                return d
    raise AssertionError("could not obtain the duckdb dialect")


def column(name, type_, nullable, identity=False, physical=None):
    c = {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": identity, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }
    if physical is not None:
        c["meta"] = {"physical_type": physical}
    return c


def node(unique_id, resource_type, package, columns, file_path):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": "t", "database": None, "schema": "main", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns,
        "primary_key": {"name": "pk_t", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [], "foreign_keys": [], "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": file_path,
    }


def manifest_dict(mt, project_name, n):
    return {
        "metadata": mt.new_metadata(),
        "project_name": project_name, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n},
    }


def build(seq_nullable):
    mt = load_dep("manifest-types")
    desired = node(
        "entity.shop.t", "entity", "shop",
        [column("id", "bigint", False), column("name", "string", True),
         column("seq", "bigint", seq_nullable, identity=True)],
        "models/t.yml",
    )
    actual = node(
        "table.main.t", "table", None,
        [column("id", "bigint", False, physical="BIGINT"),
         column("name", "string", True, physical="VARCHAR")],
        None,
    )
    manifest = mt.manifest_from_dict(manifest_dict(mt, "shop", desired))
    catalog = mt.manifest_from_dict(manifest_dict(mt, None, actual))
    return manifest, catalog


def steps_of(p):
    return list(field(p, "steps"))


def step_text(step):
    parts = [str(field(step, "description") or "")]
    try:
        parts.append(json.dumps(field(step, "reasons"), default=str))
    except Exception:
        parts.append(str(field(step, "reasons")))
    return " ".join(parts)


def test_identity_not_null_add_column_rebuild_is_safe():
    manifest, catalog = build(seq_nullable=False)
    p = migration_planner.plan(manifest, catalog, duckdb_dialect())
    steps = [s for s in steps_of(p) if field(s, "relation_key") == "main.t"]
    rebuild = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuild, [field(s, "kind") for s in steps_of(p)]

    groups = [g for g in migration_planner.group_steps(steps_of(p))
              if field(g, "kind") == "rebuild_table"]
    assert len(groups) == 1
    assert field(groups[0], "classification") == "safe"

    for s in rebuild:
        assert field(s, "classification") == "safe"
    assert any("add_column not supported on duckdb" in step_text(s) for s in rebuild), \
        [step_text(s) for s in rebuild]
    assert not any(field(s, "kind") == "add_column" for s in steps)
    assert field(p, "has_destructive") is False


def test_identity_nullable_add_column_is_not_rebuilt():
    manifest, catalog = build(seq_nullable=True)
    p = migration_planner.plan(manifest, catalog, duckdb_dialect())
    steps = [s for s in steps_of(p) if field(s, "relation_key") == "main.t"]
    assert not any(field(s, "kind") == "rebuild_table" for s in steps_of(p))

    add = [s for s in steps if field(s, "kind") == "add_column"]
    assert add, [field(s, "kind") for s in steps_of(p)]
    statements = []
    for s in add:
        for part in str(field(s, "sql")).split(";"):
            if part.strip():
                statements.append(part.strip())
    assert len(statements) == 2, statements
    assert statements[0].upper().startswith("CREATE SEQUENCE"), statements
    second = statements[1]
    assert second.upper().startswith("ALTER TABLE"), statements
    assert "ADD COLUMN" in second.upper(), statements
    assert "seq" in second.lower(), statements