# hotdocs-criterion: sha256:88d35ea5801a3a6ff1072c0a251997ade111aa7a47f1e2f86ad649fb56936b69
import dataclasses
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


def _candidate_gen_dirs():
    seen = []
    starts = [Path(migration_planner.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dep_path(slug)
    assert path is not None, "cannot find dependency " + slug
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_wary(dialect_core):
    BaseDialect = dialect_core.BaseDialect

    class Wary(BaseDialect):
        name = "wary"
        variant = None

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            base_caps = getattr(BaseDialect, "capabilities", None)
            if not dataclasses.is_dataclass(base_caps):
                base_caps = BaseDialect().capabilities
            self.capabilities = dataclasses.replace(base_caps, dialect="wary")

        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check":
                return "unchecked " + field(k, "name")
            return None

    return Wary


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _node(mt, unique_id, resource_type, package, name, columns, checks=None,
          unique_keys=None, original_file_path=None):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=unique_keys or [],
        foreign_keys=[],
        checks=checks or [],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def _entity(mt, name, columns, checks=None, unique_keys=None):
    return _node(mt, "entity.shop." + name, "entity", "shop", name, columns,
                 checks=checks, unique_keys=unique_keys,
                 original_file_path="models/" + name + ".yml")


def _table(mt, name, columns, checks=None):
    return _node(mt, "table.core." + name, "table", None, name, columns, checks=checks)


def _col(mt, name):
    return mt.Column(name=name, type="bigint", nullable=True, default=None)


def _cat_col(mt, name):
    return mt.Column(name=name, type="bigint", nullable=True, default=None,
                     meta={"physical_type": "BIGINT"})


def _desired(mt):
    t = _entity(
        mt, "t", [_col(mt, "amount")],
        checks=[mt.Check(name="ck_t_amount", expression="amount >= 0")],
        unique_keys=[mt.KeyConstraint(name="uq_t", columns=["amount"])],
    )
    u = _entity(
        mt, "u", [_col(mt, "n")],
        checks=[mt.Check(name="ck_u_n", expression="n > 0")],
    )
    return _manifest(mt, {t.unique_id: t, u.unique_id: u})


def _step_mentions(step, cname):
    reasons = field(step, "reasons") or []
    for r in reasons:
        if field(r, "constraint") == cname:
            return True
    if not reasons:
        return cname in (field(step, "description") or "")
    return False


def test_ac_plan_016_add_constraint_warning_on_existing_table():
    dialect_core = _load_dep("dialect-core")
    mt = _load_dep("manifest-types")
    Wary = _make_wary(dialect_core)

    # Part 1
    catalog = _manifest(mt, {"table.core.t": _table(mt, "t", [_cat_col(mt, "amount")])},
                        project_name=None)
    p = migration_planner.plan(_desired(mt), catalog, Wary())
    warnings = list(field(p, "warnings"))
    assert warnings.count("unchecked ck_t_amount") == 1, warnings
    assert not any("ck_u_n" in w for w in warnings), warnings
    assert not any("uq_t" in w for w in warnings), warnings

    # Part 2
    catalog2 = _manifest(
        mt,
        {"table.core.t": _table(
            mt, "t", [_cat_col(mt, "amount")],
            checks=[mt.Check(name="ck_t_amount", expression="amount > 0")],
        )},
        project_name=None,
    )
    prev_t = _entity(mt, "t", [_col(mt, "amount")],
                     checks=[mt.Check(name="ck_t_amount", expression="amount > 0")])
    previous = _manifest(mt, {prev_t.unique_id: prev_t})
    p2 = migration_planner.plan(_desired(mt), catalog2, Wary(), previous=previous)
    steps = [s for s in field(p2, "steps") if _step_mentions(s, "ck_t_amount")]
    kinds = [field(s, "kind") for s in steps]
    assert kinds == ["drop_constraint", "add_constraint"], kinds
    warnings2 = list(field(p2, "warnings"))
    assert warnings2.count("unchecked ck_t_amount") == 1, warnings2