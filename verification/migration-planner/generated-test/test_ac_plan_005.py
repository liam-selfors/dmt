# hotdocs-criterion: sha256:77d00939ce2977029a8f5be50f61f985609dd379e125dadf8b67c5984a4d573b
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def load_dependency(slug):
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


def _column(name, type_text, meta=None):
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
        "meta": meta or {},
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


def _build(manifest_types):
    desired = _node(
        "entity.shop.t",
        "entity",
        "shop",
        [_column("amount", "decimal(12,2)")],
        "models/t.yml",
    )
    current = _node(
        "table.core.t",
        "table",
        None,
        [_column("amount", "decimal(10,2)", {"physical_type": "DECIMAL(10,2)"})],
        None,
    )
    manifest = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": "shop",
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"entity.shop.t": desired},
        }
    )
    catalog = manifest_types.manifest_from_dict(
        {
            "metadata": manifest_types.new_metadata(),
            "project_name": None,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {"table.core.t": current},
        }
    )
    return manifest, catalog


def _make_lake_dialect_class(dialect_core):
    class LakeDialect(dialect_core.BaseDialect):
        name = "lake"

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            raise dialect_core.UnsupportedOperation(
                "alter_column_type not supported on lake"
            )

    return LakeDialect


def test_ac_plan_005_unsupported_alter_type_rebuilds_table(tmp_path):
    manifest_types = load_dependency("manifest-types")
    dialect_core = load_dependency("dialect-core")
    LakeDialect = _make_lake_dialect_class(dialect_core)

    manifest, catalog = _build(manifest_types)

    p = migration_planner.plan(manifest, catalog, LakeDialect())

    # Expected statements: the dialect's own rebuild_table rendering.
    expected_manifest, expected_catalog = _build(manifest_types)
    ref_dialect = LakeDialect()
    ref_dialect.bind(expected_manifest)
    desired_node = expected_manifest.nodes["entity.shop.t"]
    catalog_node = expected_catalog.nodes["table.core.t"]
    resolved = dialect_core.resolve_enforcement(desired_node, ref_dialect.capabilities)
    modes = field(resolved, "modes")
    expected_sql = ref_dialect.rebuild_table(catalog_node, desired_node, modes)
    assert expected_sql, "dialect rebuild_table rendered no statements"

    steps = list(field(p, "steps"))
    assert [field(s, "sql") for s in steps] == list(expected_sql)

    # One change: rebuild_table for core.t, destructive.
    groups = migration_planner.group_steps(steps)
    assert len(groups) == 1
    assert field(groups[0], "kind") == "rebuild_table"
    assert field(groups[0], "classification") == "destructive"
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "relation_key") == "core.t"
        assert field(s, "unique_id") == "entity.shop.t"
    summary = field(p, "summary")
    assert field(summary, "destructive") == 1
    assert field(summary, "additive") == 0
    assert field(summary, "safe") == 0
    assert field(p, "has_destructive") is True

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "alter_column_type not supported on lake" in w
        for w in warnings
    ), warnings

    expected_reasons = None
    for s in steps:
        reasons = list(field(s, "reasons"))
        assert len(reasons) == 1
        r = reasons[0]
        assert isinstance(r, dict)
        assert set(r.keys()) == {
            "kind",
            "column",
            "constraint",
            "constraint_kind",
            "detail",
            "message",
        }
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
            + r["message"]
            + ")"
        )
        if expected_reasons is None:
            expected_reasons = reasons
        else:
            assert reasons == expected_reasons

    # Round trip through plan.json.
    target_dir = tmp_path / "target"
    target_dir.mkdir()
    migration_planner.write_plan(p, str(target_dir))
    reread = migration_planner.read_plan(os.path.join(str(target_dir), "plan.json"))
    reread_steps = list(field(reread, "steps"))
    assert len(reread_steps) == len(steps)
    for s in reread_steps:
        assert list(field(s, "reasons")) == expected_reasons