# hotdocs-criterion: sha256:e06c7f0c0ca49548f68741d253cbe029214045d56bca6ed788c23b2c75df5279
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _build():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    desired_node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="amount", type="decimal(12,2)")],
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
        columns=[
            mt.Column(
                name="amount",
                type="decimal(10,2)",
                meta={"physical_type": "DECIMAL(10,2)"},
            )
        ],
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

    base_caps = dc.BaseDialect().capabilities

    class LakeDialect(dc.BaseDialect):
        name = "lake"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                base_caps, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            if not self.capabilities.alter_type:
                raise dc.UnsupportedOperation(
                    "alter_column_type not supported on lake"
                )
            return super().alter_column_type(n, c, old=old)

    return mt, dc, manifest, catalog, desired_node, catalog_node, LakeDialect


def test_ac_plan_005_rebuild_when_alter_type_unsupported(tmp_path):
    mt, dc, manifest, catalog, desired_node, catalog_node, LakeDialect = _build()

    p = migration_planner.plan(manifest, catalog, LakeDialect())

    expected_sql = list(
        LakeDialect().bind(manifest).rebuild_table(catalog_node, desired_node, {})
    )
    assert expected_sql

    steps = list(field(p, "steps"))
    assert [field(s, "sql") for s in steps] == expected_sql

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    g = groups[0]
    assert field(g, "kind") == "rebuild_table"
    assert field(g, "classification") == "destructive"
    assert field(g, "unique_id") == "entity.shop.t"

    summary = field(p, "summary")
    assert summary == {"additive": 0, "safe": 0, "destructive": 1}
    assert field(p, "has_destructive") is True

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "alter_column_type not supported on lake" in w
        for w in warnings
    ), warnings

    expected_detail = {
        "from_type": "DECIMAL(10,2)",
        "to_type": "DECIMAL(12,2)",
        "change": "widening",
    }
    expected_reasons = None
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "unique_id") == "entity.shop.t"
        assert field(s, "relation_key") == "core.t"
        reasons = list(field(s, "reasons"))
        assert len(reasons) == 1
        r = reasons[0]
        assert isinstance(r, dict)
        assert list(r.keys()) == [
            "kind",
            "column",
            "constraint",
            "constraint_kind",
            "detail",
            "message",
        ]
        assert r["kind"] == "alter_column_type"
        assert r["column"] == "amount"
        assert r["constraint"] is None
        assert r["constraint_kind"] is None
        assert r["detail"] == expected_detail
        assert isinstance(r["message"], str) and r["message"]
        assert field(s, "description") == (
            "rebuild core.t: alter_column_type not supported on lake ("
            + r["message"]
            + ")"
        )
        if expected_reasons is None:
            expected_reasons = reasons
        else:
            assert reasons == expected_reasons

    target_dir = tmp_path / "target"
    target_dir.mkdir()
    migration_planner.write_plan(p, str(target_dir))
    reread = migration_planner.read_plan(os.path.join(str(target_dir), "plan.json"))
    reread_steps = list(field(reread, "steps"))
    assert len(reread_steps) == len(steps)
    for rs in reread_steps:
        assert [dict(x) for x in field(rs, "reasons")] == expected_reasons