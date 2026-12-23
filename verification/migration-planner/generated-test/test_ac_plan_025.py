# hotdocs-criterion: sha256:8f5f354bfcab41aafb48597634672abb62131e2f250e4ee05966464d8f0b627e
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), module_name)


def _make_dialect(dc):
    class LakeDialect(dc.BaseDialect):
        name = "lake"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return LakeDialect()


def _catalog(mt):
    alpha = mt.Node(
        unique_id="table.core.alpha",
        resource_type="table",
        package=None,
        name="alpha",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
            mt.Column(name="zeta_id", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
        ],
        primary_key=None,
        foreign_keys=[],
        checks=[mt.Check(name="ck_alpha", expression="id > 0")],
        original_file_path=None,
    )
    zeta = mt.Node(
        unique_id="table.core.zeta",
        resource_type="table",
        package=None,
        name="zeta",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False,
                      meta={"physical_type": "INTEGER"}),
        ],
        primary_key=mt.KeyConstraint(name="pk_zeta", columns=["id"]),
        foreign_keys=[],
        checks=[mt.Check(name="ck_zeta", expression="id > 0")],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.alpha": alpha, "table.core.zeta": zeta},
    )


def _manifest(mt):
    alpha = mt.Node(
        unique_id="entity.shop.alpha",
        resource_type="entity",
        package="shop",
        name="alpha",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=True),
            mt.Column(name="zeta_id", type="integer", nullable=True),
        ],
        primary_key=None,
        foreign_keys=[
            mt.ForeignKey(
                name="fk_alpha_zeta",
                columns=["zeta_id"],
                ref_unique_id="entity.shop.zeta",
                referenced_columns=["id"],
            )
        ],
        checks=[],
        original_file_path="models/alpha.yml",
    )
    zeta = mt.Node(
        unique_id="entity.shop.zeta",
        resource_type="entity",
        package="shop",
        name="zeta",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_zeta", columns=["id"]),
        foreign_keys=[],
        checks=[],
        original_file_path="models/zeta.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.alpha": alpha, "entity.shop.zeta": zeta},
    )


def test_ac_plan_025_rebuild_of_referenced_table_comes_first():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    dialect = _make_dialect(dc)

    p = migration_planner.plan(_manifest(mt), _catalog(mt), dialect)
    steps = list(field(p, "steps"))

    zeta_positions = [
        i for i, s in enumerate(steps)
        if field(s, "kind") == "rebuild_table"
        and field(s, "unique_id") == "entity.shop.zeta"
    ]
    alpha_positions = [
        i for i, s in enumerate(steps)
        if field(s, "kind") == "rebuild_table"
        and field(s, "unique_id") == "entity.shop.alpha"
    ]

    summary = [
        (field(s, "phase"), field(s, "kind"), field(s, "unique_id")) for s in steps
    ]
    assert zeta_positions, "no rebuild_table step for entity.shop.zeta: " + repr(summary)
    assert alpha_positions, "no rebuild_table step for entity.shop.alpha: " + repr(summary)
    assert max(zeta_positions) < min(alpha_positions), repr(summary)