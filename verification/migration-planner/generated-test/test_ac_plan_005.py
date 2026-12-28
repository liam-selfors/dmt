# hotdocs-criterion: sha256:c4d96ee6a1319ec16cb43e7a4cd73ca6c3314e4a88acad2fd75b6cfee41ebd9f
import dataclasses
import importlib.util
import os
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


def _gen_candidates():
    here = Path(migration_planner.__file__).resolve()
    out = []
    for p in here.parents:
        if p.name == "gen":
            out.append(p)
    for p in here.parents:
        out.append(p / "gen")
    out.append(Path.cwd() / "gen")
    for p in Path.cwd().resolve().parents:
        out.append(p / "gen")
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for g in _gen_candidates():
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot find dependency " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_lake(dialect_core):
    caps = dataclasses.replace(
        dialect_core.BaseDialect.capabilities, dialect="lake", alter_type=False
    )

    class Lake(dialect_core.BaseDialect):
        name = "lake"
        variant = None
        capabilities = caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"
            self.variant = None
            self.capabilities = caps

    return Lake


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _desired_node(mt):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[mt.Column(name="amount", type="decimal(12,2)")],
        original_file_path="models/t.yml",
    )


def _catalog_node(mt):
    return mt.Node(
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


def _reason_dict(r):
    return {
        k: field(r, k)
        for k in ("kind", "column", "constraint", "constraint_kind", "detail", "message")
    }


def test_ac_plan_005_rebuild_when_alter_type_unsupported(tmp_path):
    dialect_core = _load_dep("dialect-core")
    mt = _load_dep("manifest-types")
    Lake = _make_lake(dialect_core)

    desired = _desired_node(mt)
    catalog_node = _catalog_node(mt)
    manifest = _manifest(mt, "shop", {"entity.shop.t": desired})
    catalog = _manifest(mt, None, {"table.core.t": catalog_node})

    p = migration_planner.plan(manifest, catalog, Lake())

    steps = list(field(p, "steps"))
    assert steps, "expected rebuild steps"

    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    g = groups[0]
    assert field(g, "kind") == "rebuild_table"
    assert field(g, "classification") == "destructive"

    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "relation_key") == "core.t"

    expected_sql = Lake().bind(manifest).rebuild_table(
        _catalog_node(mt), _desired_node(mt), {}
    )
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "alter_column_type not supported on lake" in w for w in warnings
    ), warnings

    expected_reasons = None
    for s in steps:
        reasons = list(field(s, "reasons"))
        assert len(reasons) == 1
        r = _reason_dict(reasons[0])
        assert r["kind"] == "alter_column_type"
        assert r["column"] == "amount"
        assert r["detail"] == {
            "from_type": "DECIMAL(10,2)",
            "to_type": "DECIMAL(12,2)",
            "change": "widening",
        }
        assert isinstance(r["message"], str) and r["message"]
        assert field(s, "description") == (
            "rebuild core.t: alter_column_type not supported on lake (" + r["message"] + ")"
        )
        if expected_reasons is None:
            expected_reasons = [r]
        else:
            assert [r] == expected_reasons

    target_dir = str(tmp_path / "target")
    os.makedirs(target_dir, exist_ok=True)
    migration_planner.write_plan(p, target_dir)
    p2 = migration_planner.read_plan(os.path.join(target_dir, "plan.json"))
    steps2 = list(field(p2, "steps"))
    assert len(steps2) == len(steps)
    for s in steps2:
        assert [_reason_dict(r) for r in field(s, "reasons")] == expected_reasons