# hotdocs-criterion: sha256:90b5b0c90affca8c09c4089689763f142d1505cc560fe6030479dbaf4837e7bd
import dataclasses
import importlib.util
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


def _candidate_gen_dirs():
    dirs = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
        cand = p / "gen"
        if cand.is_dir():
            dirs.append(cand)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def _dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _dialects():
    dc = _dependency("dialect-core")
    BaseDialect = dc.BaseDialect
    UnsupportedOperation = dc.UnsupportedOperation

    class Lake(BaseDialect):
        def alter_column_nullable(self, n, c):
            raise UnsupportedOperation("alter_column_nullable not supported on ansi")

    class Dx(BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect=self.name, index_blocks_alter=True
            )

    return Lake, Dx


def _col(mt, name, nullable=True, catalog=False):
    kwargs = dict(name=name, type="integer", nullable=nullable)
    if catalog:
        kwargs["meta"] = {"physical_type": "INTEGER"}
    return mt.Column(**kwargs)


def _defaults():
    return {"enforcement": "auto", "strict_constraints": False}


def build_catalog():
    mt = _dependency("manifest-types")
    parent = mt.Node(
        unique_id="table.core.parent",
        resource_type="table",
        package=None,
        name="parent",
        schema="core",
        columns=[_col(mt, "id", catalog=True)],
        primary_key=mt.KeyConstraint(name="pk_parent", columns=["id"], enforcement="auto"),
        original_file_path=None,
    )
    old_t = mt.Node(
        unique_id="table.core.old_t",
        resource_type="table",
        package=None,
        name="old_t",
        schema="core",
        columns=[_col(mt, "id", catalog=True), _col(mt, "parent_id", catalog=True)],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_old",
                columns=["parent_id"],
                ref_unique_id="table.core.parent",
                referenced_columns=["id"],
            )
        ],
        indexes=[mt.Index(name="ix_t", columns=["id"], unique=False)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults=_defaults(),
        nodes={parent.unique_id: parent, old_t.unique_id: old_t},
    )


def build_manifest():
    mt = _dependency("manifest-types")
    parent = mt.Node(
        unique_id="entity.shop.parent",
        resource_type="entity",
        package="shop",
        name="parent",
        schema="core",
        columns=[_col(mt, "id")],
        primary_key=mt.KeyConstraint(name="pk_parent", columns=["id"], enforcement="auto"),
        original_file_path="models/parent.yml",
    )
    t = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[_col(mt, "id", nullable=False), _col(mt, "parent_id")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_old",
                columns=["parent_id"],
                ref_unique_id="entity.shop.parent",
                referenced_columns=["id"],
            )
        ],
        indexes=[mt.Index(name="ix_t", columns=["id"], unique=False)],
        renamed_from="old_t",
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults=_defaults(),
        nodes={parent.unique_id: parent, t.unique_id: t},
    )


def step_tuple(s):
    return (
        field(s, "phase"),
        field(s, "kind"),
        field(s, "classification"),
        field(s, "unique_id"),
        field(s, "relation_key"),
        field(s, "description"),
    )


def test_ac_plan_030_lake_rebuild():
    Lake, _ = _dialects()
    p = migration_planner.plan(build_manifest(), build_catalog(), Lake())
    steps = list(field(p, "steps"))
    assert len(steps) >= 2, [step_tuple(s) for s in steps]
    first = steps[0]
    assert step_tuple(first) == (
        "drop_constraint",
        "drop_constraint",
        "safe",
        "entity.shop.t",
        "core.old_t",
        "drop foreign_key fk_old on core.old_t",
    )
    assert list(field(first, "reasons")) == []
    for s in steps[1:]:
        assert field(s, "kind") == "rebuild_table", step_tuple(s)
        assert field(s, "relation_key") == "core.t", step_tuple(s)
    assert list(field(p, "warnings")) == [
        "rebuilding core.t: alter_column_nullable not supported on ansi"
    ]


def test_ac_plan_030_dx_index_drop_and_recreate():
    _, Dx = _dialects()
    p = migration_planner.plan(build_manifest(), build_catalog(), Dx())
    steps = list(field(p, "steps"))
    tuples = [step_tuple(s) for s in steps]
    drop = (
        "drop_constraint",
        "drop_index",
        "safe",
        "entity.shop.t",
        "core.old_t",
        "drop index ix_t on core.old_t",
    )
    add = (
        "index",
        "add_index",
        "safe",
        "entity.shop.t",
        "core.t",
        "create index ix_t on core.t",
    )
    assert drop in tuples, tuples
    assert add in tuples, tuples
    for s in steps:
        if step_tuple(s) in (drop, add):
            assert list(field(s, "reasons")) == []