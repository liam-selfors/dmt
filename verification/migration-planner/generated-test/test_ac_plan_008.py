# hotdocs-criterion: sha256:4b27b1a1bd17c839d4ff7d23f1fa67e885bab3e4ac79902d8061606f28975aab
import importlib.util
import json
import os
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build_inputs():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    customer_id = mt.Column(
        name="customer_id",
        type="bigint",
        nullable=False,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    name_col = mt.Column(
        name="name",
        type="string(100)",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    pk = mt.KeyConstraint(name="pk_customer", columns=["customer_id"], enforcement="auto")
    node = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[customer_id, name_col],
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/customer.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": node},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )
    dialect = dc.BaseDialect()
    return manifest, catalog, dialect


def test_ac_plan_008_write_and_read_plan_roundtrip_and_errors(tmp_path):
    repo_root = _gen_dir().parent
    manifest, catalog, dialect = _build_inputs()

    original = migration_planner.plan(
        manifest, catalog, dialect, repo_root=str(repo_root)
    )
    assert len(field(original, "steps")) >= 1

    target = tmp_path / "target"
    migration_planner.write_plan(original, str(target))

    plan_json = target / "plan.json"
    plan_sql = target / "plan.sql"
    assert plan_json.is_file()

    # The first read equals the original plan.
    restored = migration_planner.read_plan(str(plan_json))
    assert migration_planner.plan_to_dict(restored) == migration_planner.plan_to_dict(original)
    assert restored == original

    # plan.sql exists.
    assert plan_sql.is_file()

    # A missing path raises PlanError.
    missing = tmp_path / "nowhere" / "plan.json"
    assert not missing.exists()
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(missing))

    # A plan.json whose dmt_schema_version is 9 raises PlanError.
    data = json.loads(plan_json.read_text(encoding="utf-8"))
    data["metadata"]["dmt_schema_version"] = 9
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    bad_path = bad_dir / "plan.json"
    bad_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(migration_planner.PlanError):
        migration_planner.read_plan(str(bad_path))