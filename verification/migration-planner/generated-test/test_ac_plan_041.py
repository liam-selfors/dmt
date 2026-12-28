# hotdocs-criterion: sha256:f62d21af937b74c597d6c71ab401365757075471fda4d560ef39913357ae6e8e
import importlib.util
import json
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    for start in (Path(migration_planner.__file__).resolve(), Path(__file__).resolve()):
        for p in start.parents:
            if p.name == "gen":
                roots.append(p)
            g = p / "gen"
            if g.is_dir():
                roots.append(g)
    seen = set()
    for g in roots:
        if g in seen:
            continue
        seen.add(g)
        base = g / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            yield flat
        elif pkg.is_file():
            yield pkg


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for path in _candidate_paths(slug):
        return load_module(str(path), module_name)
    raise AssertionError("cannot locate dependency " + slug)


def _col(mt, name, type_, nullable=True):
    return mt.Column(name=name, type=type_, nullable=nullable)


def _catalog(mt):
    t = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            _col(mt, "id", "integer", False),
            _col(mt, "a", "integer", True),
            _col(mt, "b", "string(10)", True),
            _col(mt, "c", "string(20)", True),
            _col(mt, "d", "integer", False),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        indexes=[mt.Index(name="ix_t_d", columns=["d"], unique=True)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": t},
    )


def _manifest(mt):
    t = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        description="T",
        columns=[
            _col(mt, "id", "integer", False),
            _col(mt, "a", "integer", False),
            _col(mt, "b", "string(20)", True),
            _col(mt, "c", "string(10)", True),
            _col(mt, "d", "integer", True),
            _col(mt, "e", "integer", True),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"])],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t_self",
                columns=["e"],
                ref_unique_id="entity.shop.t",
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name="ck_t_a", expression="a > 0")],
        indexes=[
            mt.Index(name="ix_t_b", columns=["b"], unique=False),
            mt.Index(name="ux_t_c", columns=["c"], unique=True),
            mt.Index(name="ux_t_d", columns=["D"], unique=True),
        ],
        original_file_path="models/t.yml",
    )
    n = mt.Node(
        unique_id="entity.shop.n",
        resource_type="entity",
        package="shop",
        name="n",
        database=None,
        schema="core",
        columns=[_col(mt, "id", "integer", False), _col(mt, "x", "integer", False)],
        primary_key=mt.KeyConstraint(name="pk_n", columns=["id"]),
        checks=[mt.Check(name="ck_n_x", expression="x > 0")],
        indexes=[mt.Index(name="ux_n_x", columns=["x"], unique=True)],
        original_file_path="models/n.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": t, "entity.shop.n": n},
    )


def _lower(v):
    return v.lower() if isinstance(v, str) else v


def _key(step):
    reasons = field(step, "reasons") or []
    if reasons:
        r = reasons[0]
        return (field(step, "kind"), _lower(field(r, "column")), _lower(field(r, "constraint")))
    return (field(step, "kind"), None, None)


EXPECTED = {
    ("alter_column_type", "c", None),
    ("alter_column_nullable", "a", None),
    ("add_constraint", None, "uq_t_a"),
    ("add_constraint", None, "ck_t_a"),
    ("add_constraint", None, "fk_t_self"),
    ("add_index", None, "ux_t_c"),
}


def test_ac_plan_041(tmp_path):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    p = migration_planner.plan(_manifest(mt), _catalog(mt), dc.BaseDialect())
    steps = list(field(p, "steps"))
    assert steps

    refused = [s for s in steps if field(s, "can_be_refused") is True]
    assert len(refused) == 6, [(_key(s), field(s, "unique_id")) for s in refused]
    for s in refused:
        assert field(s, "unique_id") == "entity.shop.t"
    refused_keys = [_key(s) for s in refused]
    assert set(refused_keys) == EXPECTED
    assert len(set(refused_keys)) == 6

    refused_ids = {id(s) for s in refused}
    for s in steps:
        if id(s) not in refused_ids:
            assert field(s, "can_be_refused") is False

    t_steps = [s for s in steps if field(s, "unique_id") == "entity.shop.t"]
    for k in EXPECTED:
        matches = [s for s in t_steps if _key(s) == k]
        assert len(matches) == 1, k
        cls = field(matches[0], "classification")
        if k == ("alter_column_type", "c", None):
            assert cls == "destructive"
        else:
            assert cls == "safe"

    n_steps = [s for s in steps if field(s, "unique_id") == "entity.shop.n"]
    assert n_steps
    for s in n_steps:
        assert field(s, "classification") == "additive"
        assert field(s, "can_be_refused") is False

    target = tmp_path / "target"
    target.mkdir()
    migration_planner.write_plan(p, str(target))
    plan_json = target / "plan.json"
    assert plan_json.is_file()

    read_back = migration_planner.read_plan(str(plan_json))
    rb_steps = list(field(read_back, "steps"))
    assert len(rb_steps) == len(steps)
    by_index = {field(s, "index"): field(s, "can_be_refused") for s in steps}
    for s in rb_steps:
        assert field(s, "can_be_refused") is by_index[field(s, "index")]

    data = json.loads(plan_json.read_text())
    for s in data["steps"]:
        s.pop("can_be_refused", None)
    stripped = tmp_path / "stripped"
    stripped.mkdir()
    stripped_json = stripped / "plan.json"
    stripped_json.write_text(json.dumps(data))
    old = migration_planner.read_plan(str(stripped_json))
    old_steps = list(field(old, "steps"))
    assert len(old_steps) == len(steps)
    for s in old_steps:
        assert field(s, "can_be_refused") is False