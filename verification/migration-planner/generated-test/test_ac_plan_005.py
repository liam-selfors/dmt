# hotdocs-criterion: sha256:dfb3966be83d80c9d48ac3d943e16ac2932ca578a35828317a7b90610844cff7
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


def _load_dep(slug):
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


def _reason_dict(r):
    return {
        "kind": field(r, "kind"),
        "column": field(r, "column"),
        "constraint": field(r, "constraint"),
        "constraint_kind": field(r, "constraint_kind"),
        "detail": dict(field(r, "detail") or {}),
        "message": field(r, "message"),
    }


def test_ac_plan_005_rebuild_when_alter_type_unsupported(tmp_path):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    class LakeDialect(dc.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.variant = None
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            raise dc.UnsupportedOperation("alter_column_type not supported on lake")

    desired_node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="amount", type="decimal(12,2)", nullable=True)],
        primary_key=None,
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": desired_node},
    )

    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(
                name="amount",
                type="decimal(10,2)",
                nullable=True,
                meta={"physical_type": "DECIMAL(10,2)"},
            )
        ],
        primary_key=None,
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": catalog_node},
    )

    p = migration_planner.plan(manifest, catalog, LakeDialect())

    expected_dialect = LakeDialect().bind(manifest)
    modes = dc.resolve_enforcement(desired_node, expected_dialect.capabilities).modes
    expected_sql = list(expected_dialect.rebuild_table(catalog_node, desired_node, modes))

    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    g = groups[0]
    assert field(g, "kind") == "rebuild_table"
    assert field(g, "classification") == "destructive"

    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "relation_key") == "core.t"
    assert [field(s, "sql") for s in steps] == expected_sql

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "alter_column_type not supported on lake" in w for w in warnings
    ), warnings

    expected_reasons = None
    for s in steps:
        reasons = list(field(s, "reasons"))
        assert len(reasons) == 1
        r = _reason_dict(reasons[0])
        assert isinstance(reasons[0], dict)
        assert r["kind"] == "alter_column_type"
        assert r["column"] == "amount"
        assert r["detail"] == {
            "from_type": "DECIMAL(10,2)",
            "to_type": "DECIMAL(12,2)",
            "change": "widening",
        }
        assert field(s, "description") == (
            "rebuild core.t: alter_column_type not supported on lake (" + r["message"] + ")"
        )
        if expected_reasons is None:
            expected_reasons = [r]
        else:
            assert [r] == expected_reasons

    target_dir = tmp_path / "target"
    target_dir.mkdir()
    migration_planner.write_plan(p, str(target_dir))
    back = migration_planner.read_plan(str(target_dir / "plan.json"))
    back_steps = list(field(back, "steps"))
    assert len(back_steps) == len(steps)
    for s in back_steps:
        assert [_reason_dict(r) for r in field(s, "reasons")] == expected_reasons