# hotdocs-criterion: sha256:ef1639608101306765e2d2c8ed7dc25fe98db4907d006905e4548b44defa881d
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


def _gen_candidates():
    seen = []
    starts = []
    try:
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def deps():
    return load_dep("manifest-types"), load_dep("dialect-core")


def column(name):
    return {
        "name": name, "type": "integer", "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def node(unique_id, resource_type, package, name, columns, *, primary_key=None,
         foreign_keys=None, checks=None, original_file_path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [column(c) for c in columns],
        "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": checks or [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": original_file_path,
    }


def pk(name, cols):
    return {"name": name, "columns": list(cols), "enforcement": "native"}


def fk(name, cols, ref, ref_cols):
    return {
        "name": name, "columns": list(cols), "ref_unique_id": ref,
        "referenced_columns": list(ref_cols), "on_delete": "no_action",
        "on_update": "no_action", "cardinality": "many_to_one", "optional": False,
        "enforcement": "native",
    }


def check(name, expr):
    return {"name": name, "expression": expr, "enforcement": "native"}


def entity(name, columns, **kw):
    return node("entity.shop." + name, "entity", "shop", name, columns,
                original_file_path="models/" + name + ".yml", **kw)


def table(name, columns, **kw):
    return node("table.core." + name, "table", None, name, columns, **kw)


def manifest(nodes, *, defaults=None):
    manifest_types, _ = deps()
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": defaults or {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def catalog(nodes):
    manifest_types, _ = deps()
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


def test_drop_constraint_foreign_keys_before_checks():
    _, dialect_core = deps()
    cat = catalog([
        table("b", ["id"], primary_key=pk("pk_b", ["id"])),
        table("a", ["id", "x"], primary_key=pk("pk_a", ["id"]),
              checks=[check("aaa_check", "x > 0")],
              foreign_keys=[fk("zz_fk", ["x"], "table.core.b", ["id"])]),
    ])
    man = manifest([
        entity("b", ["id"], primary_key=pk("pk_b", ["id"])),
        entity("a", ["id", "x"], primary_key=pk("pk_a", ["id"])),
    ])
    p = migration_planner.plan(man, cat, dialect_core.BaseDialect())
    steps = list(field(p, "steps"))
    drops = [s for s in steps if field(s, "kind") == "drop_constraint"]
    assert len(drops) == 2, [field(s, "sql") for s in steps]
    assert "zz_fk" in field(drops[0], "sql")
    assert "aaa_check" in field(drops[1], "sql")


def make_nv(dialect_core):
    base_caps = dialect_core.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, not_valid=True)
    return type("Nv", (dialect_core.BaseDialect,), {"capabilities": caps})


def test_validations_follow_add_constraint_order():
    _, dialect_core = deps()
    Nv = make_nv(dialect_core)
    cat = catalog([
        table("b", ["id", "x"], primary_key=pk("pk_b", ["id"])),
        table("a", ["id", "x"], primary_key=pk("pk_a", ["id"])),
    ])
    man = manifest(
        [
            entity("b", ["id", "x"], primary_key=pk("pk_b", ["id"]),
                   checks=[check("ck_b_x", "x > 0")]),
            entity("a", ["id", "x"], primary_key=pk("pk_a", ["id"]),
                   foreign_keys=[fk("fk_a_x", ["x"], "entity.shop.b", ["id"])]),
        ],
        defaults={"enforcement": "auto", "strict_constraints": False,
                  "constraint_validation": "deferred"},
    )
    p = migration_planner.plan(man, cat, Nv())
    steps = list(field(p, "steps"))
    descs = [field(s, "description") for s in steps]
    assert len(steps) >= 2, descs
    assert descs[-2:] == [
        "validate check ck_b_x on core.b",
        "validate foreign_key fk_a_x on core.a",
    ], descs

    adds = [i for i, s in enumerate(steps) if field(s, "kind") == "add_constraint"]
    add_ck = [i for i in adds if "ck_b_x" in field(steps[i], "sql")]
    add_fk = [i for i in adds if "fk_a_x" in field(steps[i], "sql")]
    assert add_ck and add_fk, descs
    assert add_ck[0] < add_fk[0]
    assert max(add_ck + add_fk) < len(steps) - 2