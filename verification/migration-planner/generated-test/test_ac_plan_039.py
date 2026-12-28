# hotdocs-criterion: sha256:042fae0cc03a2df22fc9ac86b88768ffb3dd3efa67d8c57d8f66ebadd658c4f3
import dataclasses
import importlib.util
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
    return next(p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_lake(dc):
    class Lake(dc.BaseDialect):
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
            caps = self.__dict__.get("_lake_caps")
            if caps is None:
                base = getattr(super(Lake, self), "capabilities")
                caps = dataclasses.replace(base, dialect="lake", constraint_names=False)
                self.__dict__["_lake_caps"] = caps
            return caps

        @capabilities.setter
        def capabilities(self, value):
            self.__dict__["_lake_caps"] = dataclasses.replace(
                value, dialect="lake", constraint_names=False
            )

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return Lake()


def col(mt, name, type_, *, accepted_values=None, meta=None):
    return mt.Column(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=accepted_values,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def node(mt, unique_id, resource_type, package, columns, *, checks=None, meta=None,
         original_file_path=None):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta=dict(meta or {}),
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=list(checks or []),
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def build(mt, with_extras):
    desired_cols = [
        col(mt, "id", "integer"),
        col(mt, "kind", "string", accepted_values=["a", "b", "c"]),
    ]
    catalog_cols = [
        col(mt, "id", "integer", meta={"physical_type": "INTEGER"}),
        col(mt, "kind", "string", meta={"physical_type": "VARCHAR"}),
    ]
    cat_meta = {}
    if with_extras:
        desired_cols.append(col(mt, "state", "string", accepted_values=["x", "y"]))
        catalog_cols.append(
            col(mt, "twice", "integer",
                meta={"physical_type": "INTEGER", "generated": "(id * 2)"})
        )
        catalog_cols.append(
            col(mt, "state", "string", accepted_values=["x", "y"],
                meta={"physical_type": "CORE.MOOD", "enum_type": "core.mood"})
        )
        cat_meta["unmodelled"] = [
            {"kind": "column", "name": "twice", "reason": "r"},
            {"kind": "index", "name": "ix_lower", "reason": "r"},
        ]
    desired = node(mt, "entity.shop.t", "entity", "shop", desired_cols,
                   original_file_path="models/t.yml")
    cat = node(
        mt, "table.core.t", "table", None, catalog_cols,
        checks=[mt.Check(name="t_kind_check", expression="(kind IN ('a', 'b'))",
                         enforcement="auto")],
        meta=cat_meta,
    )
    return manifest(mt, [desired], "shop"), manifest(mt, [cat], None)


def test_ac_plan_039_rebuild_loses_what_model_cant_hold():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    m, c = build(mt, True)
    p = migration_planner.plan(m, c, _make_lake(dc))
    steps = list(field(p, "steps"))
    assert steps
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
    assert field(p, "has_destructive") is True
    warnings = list(field(p, "warnings"))
    expected = ("rebuilding core.t loses the column twice, the index ix_lower, "
                "the enum type core.mood of state, which the model can't hold")
    assert expected in warnings, warnings
    reason_idx = [i for i, w in enumerate(warnings) if w.startswith("rebuilding core.t: ")]
    assert reason_idx, warnings
    assert warnings.index(expected) > reason_idx[0], warnings


def test_ac_plan_039_nothing_lost_plan_unchanged():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    m, c = build(mt, False)
    p = migration_planner.plan(m, c, _make_lake(dc))
    steps = list(field(p, "steps"))
    assert steps
    for s in steps:
        assert field(s, "classification") == "safe"
    for w in field(p, "warnings"):
        assert "loses" not in w, w