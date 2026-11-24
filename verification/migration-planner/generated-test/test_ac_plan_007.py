# hotdocs-criterion: sha256:52224894bbe1869ae6b99571cffa1f5961f27f5992d4da2617791bc972e840bc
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
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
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


def _build_inputs(mt):
    column = mt.Column(name="customer_id", type="bigint", nullable=False)
    name_col = mt.Column(name="customer_name", type="string(100)")
    pk = mt.KeyConstraint(name="pk_customer", columns=["customer_id"])
    node = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[column, name_col],
        primary_key=pk,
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
    return manifest, catalog, node


def test_ac_plan_007_plan_to_dict_shape():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    manifest, catalog, node = _build_inputs(mt)
    dialect = dc.BaseDialect()

    p = migration_planner.plan(manifest, catalog, dialect)
    d = migration_planner.plan_to_dict(p)

    assert isinstance(d, dict)
    expected_keys = {
        "metadata",
        "project_name",
        "target_name",
        "adapter_type",
        "steps",
        "summary",
        "has_destructive",
        "enforcement",
        "warnings",
        "unmanaged",
    }
    assert set(d.keys()) == expected_keys

    metadata = d["metadata"]
    assert field(metadata, "dmt_schema_version") == 1

    assert d["project_name"] == "shop"
    assert d["target_name"] == "dev"
    assert d["adapter_type"] == "duckdb"

    enforcement = d["enforcement"]
    assert "entity.shop.customer" in enforcement
    resolved = dc.resolve_enforcement(node, dialect.capabilities)
    expected_modes = dict(field(resolved, "modes"))
    assert dict(enforcement["entity.shop.customer"]) == expected_modes
    assert "pk_customer" in enforcement["entity.shop.customer"]

    steps = d["steps"]
    assert isinstance(steps, list)
    assert len(steps) >= 1
    assert field(steps[0], "index") == 1

    assert d["has_destructive"] is False
    assert field(d["summary"], "additive") == 1
    assert isinstance(d["warnings"], list)
    assert isinstance(d["unmanaged"], list)