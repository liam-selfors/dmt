# hotdocs-criterion: sha256:4704113b280c7395b7e5065be85a9834307584da3910a40afd5266e4fde10916
import importlib.util
import os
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


def _gen_dirs():
    found = []
    starts = []
    mp_file = getattr(migration_planner, "__file__", None)
    if mp_file:
        starts.append(Path(mp_file).resolve())
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in found:
                found.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in found:
                found.append(cand)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen not in found:
        found.append(cwd_gen)
    return found


def _dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _mods():
    if not _CACHE:
        _CACHE["mt"] = _dependency("manifest-types")
        _CACHE["dc"] = _dependency("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def _wary():
    _, dc = _mods()

    class Wary(dc.BaseDialect):
        name = "wary"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "wary"

        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check":
                return "unchecked " + field(k, "name")
            return None

    return Wary()


def _manifest(nodes, project_name="shop"):
    mt, _ = _mods()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def _entity(name, columns, checks=None, unique_keys=None):
    mt, _ = _mods()
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
        primary_key=None,
        unique_keys=unique_keys or [],
        foreign_keys=[],
        checks=checks or [],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _catalog_table(name, columns, checks=None):
    mt, _ = _mods()
    return mt.Node(
        unique_id="table.core." + name,
        resource_type="table",
        package=None,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=checks or [],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )


def _col(name, catalog=False):
    mt, _ = _mods()
    meta = {"physical_type": "BIGINT"} if catalog else {}
    return mt.Column(
        name=name, type="bigint", nullable=True, default=None, identity=False,
        description="", meta=meta,
    )


def _check(name, expression):
    mt, _ = _mods()
    return mt.Check(name=name, expression=expression, enforcement="auto")


def _desired():
    mt, _ = _mods()
    t = _entity(
        "t",
        [_col("amount")],
        checks=[_check("ck_t_amount", "amount >= 0")],
        unique_keys=[mt.KeyConstraint(name="uq_t", columns=["amount"], enforcement="auto")],
    )
    u = _entity(
        "u",
        [_col("n")],
        checks=[_check("ck_u_n", "n > 0")],
    )
    return _manifest([t, u])


def _warnings(p):
    return list(field(p, "warnings"))


def test_ac_plan_016_existing_table_check_warns_once():
    catalog = _manifest([_catalog_table("t", [_col("amount", catalog=True)])], project_name=None)
    p = migration_planner.plan(_desired(), catalog, _wary())
    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings
    for w in warnings:
        assert "ck_u_n" not in w, warnings
        assert "uq_t" not in w, warnings


def test_ac_plan_016_changed_check_drop_then_add_warns_once():
    catalog = _manifest(
        [_catalog_table(
            "t",
            [_col("amount", catalog=True)],
            checks=[_check("ck_t_amount", "amount > 0")],
        )],
        project_name=None,
    )
    previous = _manifest([
        _entity(
            "t",
            [_col("amount")],
            checks=[_check("ck_t_amount", "amount > 0")],
        )
    ])
    p = migration_planner.plan(_desired(), catalog, _wary(), previous=previous)

    ck_kinds = []
    for step in field(p, "steps"):
        reasons = field(step, "reasons") or []
        about_ck = any(field(r, "constraint") == "ck_t_amount" for r in reasons)
        if not about_ck and "ck_t_amount" in (field(step, "sql") or ""):
            about_ck = True
        if about_ck:
            ck_kinds.append(field(step, "kind"))
    assert ck_kinds == ["drop_constraint", "add_constraint"], ck_kinds

    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings