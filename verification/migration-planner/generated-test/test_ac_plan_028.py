# hotdocs-criterion: sha256:a4c30ef6ae9b597aef6297d4b56e81843c32d87593b94520c9e7c1500fff28af
import importlib.util
import re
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
    seen = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                seen.append(p)
    except Exception:
        pass
    for start in (Path.cwd().resolve(), Path(__file__).resolve()):
        for p in [start] + list(start.parents):
            g = p / "gen"
            if g.is_dir():
                seen.append(g)
            if p.name == "gen":
                seen.append(p)
    out = []
    for g in seen:
        if g not in out:
            out.append(g)
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return gen, flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return gen, pkg
    return None, None


def _dep(slug):
    module_name = slug.replace("-", "_")
    gen, path = _dep_path(slug)
    if path is None:
        pytest.skip("dependency " + slug + " not found")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return gen, existing
        except OSError:
            pass
    return gen, load_module(str(path), module_name)


@pytest.fixture
def deps():
    gen, mt = _dep("manifest-types")
    _, dc = _dep("dialect-core")
    return str(gen.parent), mt, dc


def _make_dialect(dc):
    class NoNotValidDialect(dc.BaseDialect):
        def add_constraint(self, n, kind, k, m):
            return super().add_constraint(n, kind, k, m)

    return NoNotValidDialect()


def _manifest(mt, defaults):
    uid = "entity.shop.t"
    node = mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="parent_id", type="integer", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        checks=[mt.Check(name="ck_t", expression="id > 0")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t",
                columns=["parent_id"],
                ref_unique_id=uid,
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults=dict(defaults),
        nodes={uid: node},
    )


def _catalog(mt, with_table):
    nodes = {}
    if with_table:
        nodes["table.core.t"] = mt.Node(
            unique_id="table.core.t",
            resource_type="table",
            package=None,
            name="t",
            database=None,
            schema="core",
            columns=[
                mt.Column(name="id", type="integer", nullable=False,
                          meta={"physical_type": "INTEGER"}),
                mt.Column(name="parent_id", type="integer", nullable=True,
                          meta={"physical_type": "INTEGER"}),
            ],
            original_file_path=None,
        )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={},
        nodes=nodes,
    )


def _constraint_name(step):
    reasons = field(step, "reasons") or []
    for r in reasons:
        name = field(r, "constraint")
        if name:
            return name
    m = re.search(r"ADD CONSTRAINT\s+\"?(\w+)\"?", field(step, "sql") or "")
    return m.group(1) if m else None


@pytest.mark.parametrize("defaults", [{}, {"constraint_validation": "deferred"}])
def test_ac_plan_028_dialect_without_not_valid_parameter(deps, defaults):
    repo_root, mt, dc = deps

    dialect = _make_dialect(dc)
    assert dialect.capabilities.not_valid is False

    p = migration_planner.plan(_manifest(mt, defaults), _catalog(mt, True), dialect,
                               repo_root=repo_root)
    steps = field(p, "steps")
    adds = [s for s in steps if field(s, "kind") == "add_constraint"]
    assert [_constraint_name(s) for s in adds] == ["pk_t", "ck_t", "fk_t"]

    p2 = migration_planner.plan(_manifest(mt, defaults), _catalog(mt, False),
                                _make_dialect(dc), repo_root=repo_root)
    assert p2 is not None