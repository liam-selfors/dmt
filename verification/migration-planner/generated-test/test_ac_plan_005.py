# hotdocs-criterion: sha256:7b1f72178cea68b6df8a1b6ba0ffaf57fbd06de73d28ec3bb5dd85bf9227db62
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


REASON_KEYS = ["kind", "column", "constraint", "constraint_kind", "detail", "message"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _reason_dict(r):
    if isinstance(r, dict):
        return dict(r)
    return {k: getattr(r, k) for k in REASON_KEYS}


def _make_lake_dialect(dialect_core):
    BaseDialect = dialect_core.BaseDialect
    UnsupportedOperation = dialect_core.UnsupportedOperation

    class LakeDialect(BaseDialect):
        name = "lake"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            if not self.capabilities.alter_type:
                raise UnsupportedOperation("alter_column_type not supported on lake")
            return super().alter_column_type(n, c, old=old)

    return LakeDialect


def _column(name, type_text, physical=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": physical} if physical else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def test_ac_plan_005_rebuild_when_alter_type_unsupported(tmp_path):
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")

    manifest = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.t": _node(
                "entity.shop.t", "entity", "shop",
                [_column("amount", "decimal(12,2)")], "models/t.yml",
            ),
        },
    })
    catalog = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.t": _node(
                "table.core.t", "table", None,
                [_column("amount", "decimal(10,2)", "DECIMAL(10,2)")], None,
            ),
        },
    })

    LakeDialect = _make_lake_dialect(dialect_core)
    dialect = LakeDialect()
    assert dialect.capabilities.alter_type is False

    p = migration_planner.plan(manifest, catalog, dialect)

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

    # Steps are the dialect's rebuild_table statements.
    enforcement = field(p, "enforcement")
    modes = enforcement.get("entity.shop.t", {}) if isinstance(enforcement, dict) else {}
    ref_dialect = LakeDialect()
    ref_dialect.bind(manifest)
    m_nodes = field(manifest, "nodes")
    c_nodes = field(catalog, "nodes")
    expected_sql = ref_dialect.rebuild_table(
        c_nodes["table.core.t"], m_nodes["entity.shop.t"], modes
    )
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    # Warning naming the table and reason.
    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "alter_column_type not supported on lake" in w
        for w in warnings
    ), warnings

    # Reasons and description.
    expected_reasons = None
    for s in steps:
        reasons = [_reason_dict(r) for r in field(s, "reasons")]
        assert len(reasons) == 1
        r = reasons[0]
        assert list(r.keys()) == REASON_KEYS or set(r.keys()) == set(REASON_KEYS)
        assert r["kind"] == "alter_column_type"
        assert r["column"] == "amount"
        assert r["constraint"] is None
        assert r["constraint_kind"] is None
        assert r["detail"] == {
            "from_type": "DECIMAL(10,2)",
            "to_type": "DECIMAL(12,2)",
            "change": "widening",
        }
        assert isinstance(r["message"], str) and r["message"]
        assert field(s, "description") == (
            "rebuild core.t: alter_column_type not supported on lake ("
            + r["message"] + ")"
        )
        if expected_reasons is None:
            expected_reasons = reasons
        else:
            assert reasons == expected_reasons

    # Round trip through plan.json.
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    migration_planner.write_plan(p, str(target_dir))
    plan_path = target_dir / "plan.json"
    assert plan_path.is_file()
    back = migration_planner.read_plan(str(plan_path))
    back_steps = list(field(back, "steps"))
    assert len(back_steps) == len(steps)
    for s in back_steps:
        reasons = [_reason_dict(r) for r in field(s, "reasons")]
        assert reasons == expected_reasons