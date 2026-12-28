# hotdocs-criterion: sha256:17f64c7726e16277f9b47713e2d45b5b61c483fca5e24456ebffc185b0e51157
import dataclasses
import importlib.util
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


def _gen_dirs():
    dirs = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
            break
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def load_dep(slug):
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


_DEPS = {}


def deps():
    if not _DEPS:
        _DEPS["mt"] = load_dep("manifest-types")
        _DEPS["dc"] = load_dep("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


def make_lake_dialect():
    _, dc = deps()
    BaseDialect = dc.BaseDialect
    base_caps = BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="lake", index_blocks_alter=True)

    class LakeDialect(BaseDialect):
        @property
        def name(self):
            return "lake"

        @name.setter
        def name(self, value):
            pass

        @property
        def variant(self):
            return None

        @variant.setter
        def variant(self, value):
            pass

        @property
        def capabilities(self):
            return caps

        @capabilities.setter
        def capabilities(self, value):
            pass

    return LakeDialect()


UNMODELLED = [
    {
        "kind": "index",
        "name": "ix_lower",
        "reason": "an expression or partial index can't be modelled yet",
    }
]


def make_catalog():
    mt, _ = deps()
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        meta={"unmodelled": [dict(u) for u in UNMODELLED]},
        columns=[
            mt.Column(name="id", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
            mt.Column(name="note", type="string", nullable=True,
                      meta={"physical_type": "VARCHAR"}),
        ],
        indexes=[mt.Index(name="ix_id", columns=["id"], unique=False)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def make_manifest(column_specs):
    mt, _ = deps()
    columns = [
        mt.Column(name=n, type=t, nullable=nl) for (n, t, nl) in column_specs
    ]
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=columns,
        indexes=[mt.Index(name="ix_id", columns=["id"], unique=False)],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def test_ac_plan_040_index_blocks_alter_with_unmodelled_index():
    manifest = make_manifest([
        ("id", "integer", True),
        ("note", "string", False),
    ])
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(manifest, make_catalog(), make_lake_dialect())
    assert list(field(excinfo.value, "messages")) == [
        "core.t: lake can't change a table that has an index, and the model "
        "can't hold ix_lower; drop it by hand first"
    ]


def test_ac_plan_040_additive_change_not_refused():
    manifest = make_manifest([
        ("id", "integer", True),
        ("note", "string", True),
        ("extra", "string", True),
    ])
    p = migration_planner.plan(manifest, make_catalog(), make_lake_dialect())
    steps = list(field(p, "steps"))
    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "classification") == "additive"
    for s in steps:
        assert field(s, "classification") == "additive"
    assert list(field(p, "unmanaged")) == ["index ix_lower on core.t"]