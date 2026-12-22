# hotdocs-criterion: sha256:0991b48121109979293b7c0bff14e0a54eb1db7b8eacb7dc03f330248bc7bcaa
"""AC-DBTX-004: every exported YAML file loads with yaml.safe_load and two
export calls with equal inputs give equal (byte-identical) results."""

import importlib.util
import sys
from pathlib import Path

import pytest

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    dirs = []
    for p in Path(dbt_exporter.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
        candidate = p / "gen"
        if candidate.is_dir() and candidate not in dirs:
            dirs.append(candidate)
    return dirs


def _load_dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _gen_dirs():
        for dirname in (slug, "comp-" + slug):
            base = gen / dirname
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            path = flat if flat.is_file() else pkg
            if path.is_file():
                return load_module(path, module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _metadata(mt):
    return {
        "dmt_schema_version": 1,
        "dmt_version": mt.dmt_version(),
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000001",
    }


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description="Customer: the 'main' table #1 - with {{ braces }} & \"quotes\"",
        subject_area="sales",
        tags=["pii", "core"],
        owner="data-team",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(
                name="email",
                type="string(255)",
                nullable=False,
                description="E-mail: primary contact",
                classification="pii",
            ),
            mt.Column(
                name="status",
                type="string(20)",
                nullable=True,
                accepted_values=["active", "inactive", "yes: maybe"],
            ),
            mt.Column(name="region", type="string(10)", nullable=True),
            mt.Column(name="country", type="char(2)", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["customer_id"]),
        unique_keys=[
            mt.KeyConstraint(name="uq_customer_email", columns=["email"]),
            mt.KeyConstraint(
                name="uq_customer_region_country", columns=["region", "country"]
            ),
        ],
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="sales",
        description="",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="line_no", type="integer", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True),
            mt.Column(name="placed_at", type="timestamp", nullable=True),
            mt.Column(name="is_paid", type="boolean", nullable=True),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id", "line_no"]
        ),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
            )
        ],
        checks=[mt.Check(name="ck_orders_amount", expression="amount >= 0")],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def _dialect(dc, manifest):
    dialect = dc.BaseDialect()
    if hasattr(dialect, "bind"):
        dialect.bind(manifest)
    return dialect


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"contracts": True},
        {"dbt_utils": False},
        {"contracts": True, "dbt_utils": False},
    ],
)
def test_export_yaml_loads_and_is_deterministic(options):
    yaml = pytest.importorskip("yaml")
    mt = _load_dependency("manifest-types", "Manifest")
    dc = _load_dependency("dialect-core", "BaseDialect")

    manifest = _build_manifest(mt)

    first = dbt_exporter.export(manifest, _dialect(dc, manifest), **options)
    second = dbt_exporter.export(manifest, _dialect(dc, manifest), **options)

    other = _build_manifest(mt)
    assert other == manifest
    third = dbt_exporter.export(other, _dialect(dc, other), **options)

    assert isinstance(first, dict)
    assert "sources/core.yml" in first
    assert "sources/sales.yml" in first

    yaml_paths = [p for p in first if p.endswith(".yml") or p.endswith(".yaml")]
    assert yaml_paths
    for path in yaml_paths:
        text = first[path]
        assert isinstance(text, str)
        loaded = yaml.safe_load(text)
        assert isinstance(loaded, dict), path
        assert loaded.get("version") == 2, path

    for path in second:
        if path.endswith(".yml") or path.endswith(".yaml"):
            yaml.safe_load(second[path])

    assert first == second
    assert first == third
    assert sorted(first) == sorted(second)
    for path in first:
        assert first[path].encode("utf-8") == second[path].encode("utf-8"), path
        assert first[path].encode("utf-8") == third[path].encode("utf-8"), path