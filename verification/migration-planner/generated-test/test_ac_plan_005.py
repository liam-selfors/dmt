# hotdocs-criterion: sha256:58ae4735f15379bb3af273ad66264a65d8baf5fe9c5c96730e014e3ba81d94d8
import dataclasses
import importlib.util
import json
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


def _planner_dir():
    return Path(migration_planner.__file__).resolve().parent


def _repo_root():
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            return p.parent
    return _planner_dir().parent


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for anc in Path(migration_planner.__file__).resolve().parents:
        base = anc / "gen" / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
        if anc.name == "gen":
            base = anc / slug
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    raise AssertionError("cannot locate dependency " + slug)


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_lake_dialect(dialect_core):
    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "lake"
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="lake", alter_type=False
            )

        def alter_column_type(self, n, c, *, old=None):
            if not self.capabilities.alter_type:
                raise dialect_core.UnsupportedOperation(
                    "alter_column_type not supported on lake"
                )
            return super().alter_column_type(n, c, old=old)

    return LakeDialect


def _node(unique_id, resource_type, package, amount_type, physical, original_file_path):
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
        "columns": [
            {
                "name": "amount",
                "type": amount_type,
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
        ],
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


def _manifests(manifest_types):
    manifest = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.t": _node(
                "entity.shop.t", "entity", "shop", "decimal(12,2)", None, "models/t.yml"
            )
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
                "table.core.t", "table", None, "decimal(10,2)", "DECIMAL(10,2)", None
            )
        },
    })
    return manifest, catalog


def _reason_dict(r):
    return {k: field(r, k) for k in
            ("kind", "column", "constraint", "constraint_kind", "detail", "message")}


def test_ac_plan_005_unsupported_alter_type_becomes_rebuild(tmp_path):
    manifest_types = load_dep("manifest-types")
    dialect_core = load_dep("dialect-core")
    LakeDialect = _make_lake_dialect(dialect_core)
    repo_root = _repo_root()

    manifest, catalog = _manifests(manifest_types)

    p = migration_planner.plan(manifest, catalog, LakeDialect(), repo_root=str(repo_root))

    # Expected rebuild statements from the dialect itself.
    ref_manifest, ref_catalog = _manifests(manifest_types)
    ref_dialect = LakeDialect().bind(ref_manifest)
    expected_sql = ref_dialect.rebuild_table(
        field(ref_catalog, "nodes")["table.core.t"],
        field(ref_manifest, "nodes")["entity.shop.t"],
        {},
    )
    assert expected_sql

    steps = list(field(p, "steps"))
    non_schema = [s for s in steps if field(s, "kind") != "create_schema"]
    assert non_schema, "plan has no steps"
    for s in non_schema:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "relation_key") == "core.t"
        assert field(s, "unique_id") == "entity.shop.t"

    assert [field(s, "sql") for s in non_schema] == list(expected_sql)

    summary = field(p, "summary")
    assert field(summary, "destructive") == 1
    assert field(summary, "additive") == 0
    assert field(summary, "safe") == 0
    assert field(p, "has_destructive") is True

    warnings = list(field(p, "warnings"))
    assert any(
        "core.t" in w and "alter_column_type not supported on lake" in w for w in warnings
    ), warnings

    first_reasons = None
    for s in non_schema:
        reasons = list(field(s, "reasons"))
        assert len(reasons) == 1
        r = _reason_dict(reasons[0])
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
        if first_reasons is None:
            first_reasons = [r]
        else:
            assert [r] == first_reasons

    target_dir = tmp_path / "target"
    target_dir.mkdir()
    migration_planner.write_plan(p, str(target_dir))
    plan_path = os.path.join(str(target_dir), "plan.json")
    assert os.path.isfile(plan_path)

    with open(plan_path, encoding="utf-8") as fh:
        json.load(fh)

    p2 = migration_planner.read_plan(plan_path)
    orig_by_index = {field(s, "index"): s for s in steps}
    read_steps = list(field(p2, "steps"))
    assert len(read_steps) == len(steps)
    for s2 in read_steps:
        s1 = orig_by_index[field(s2, "index")]
        assert [_reason_dict(r) for r in field(s2, "reasons")] == \
            [_reason_dict(r) for r in field(s1, "reasons")]
    read_rebuild = [s for s in read_steps if field(s, "kind") == "rebuild_table"]
    assert read_rebuild
    for s2 in read_rebuild:
        assert [_reason_dict(r) for r in field(s2, "reasons")] == first_reasons