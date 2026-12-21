# hotdocs-criterion: sha256:eca9e65c29982ef4523653c470503bb67c8a6190134ae4ab57e669d7d06d6878
import importlib.util
import sys
from pathlib import Path

import integrity_tests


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
        p for p in Path(integrity_tests.__file__).resolve().parents if p.name == "gen"
    )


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


def _build_manifest(mt):
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=True),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="source.shop.raw.customer",
                referenced_columns=["customer_id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[
            mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto")
        ],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    customer = mt.Node(
        unique_id="source.shop.raw.customer",
        resource_type="source",
        package="shop",
        name="customer",
        database=None,
        schema="raw",
        source_name="raw",
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[mt.Column(name="customer_id", type="bigint", nullable=True)],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/sources.yml",
    )
    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={orders.unique_id: orders, customer.unique_id: customer},
    )


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "fk_orders_customer": "test",
        "ck_orders_1": "informational",
    }
}


def test_ac_itest_001_build_tests_native_and_non_native():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest = _build_manifest(mt)

    first = integrity_tests.build_tests(manifest, MODES, dc.BaseDialect())
    first = list(first)
    first_constraints = [field(t, "constraint") for t in first]
    assert sorted(first_constraints) == ["ck_orders_1", "fk_orders_customer"]
    by_c = {field(t, "constraint"): t for t in first}
    assert field(by_c["fk_orders_customer"], "kind") == "foreign_key"
    assert field(by_c["fk_orders_customer"], "mode") == "test"
    assert field(by_c["ck_orders_1"], "kind") == "check"
    assert field(by_c["ck_orders_1"], "mode") == "informational"
    for t in first:
        assert field(t, "unique_id") == "entity.shop.orders"

    second = integrity_tests.build_tests(
        manifest, MODES, dc.BaseDialect(), include_native=True
    )
    second = list(second)
    second_constraints = [field(t, "constraint") for t in second]
    assert sorted(second_constraints) == sorted(
        ["pk_orders", "fk_orders_customer", "ck_orders_1", "id"]
    )
    by_c2 = {field(t, "constraint"): t for t in second}

    pk = by_c2["pk_orders"]
    assert field(pk, "kind") == "primary_key"
    assert field(pk, "mode") == "native"

    names = [field(t, "name") for t in second]
    assert "not_null__orders__id" in names
    nn = next(t for t in second if field(t, "name") == "not_null__orders__id")
    assert field(nn, "constraint") == "id"
    assert field(nn, "mode") == "native"
    assert field(nn, "kind") == "not_null"
    assert field(nn, "unique_id") == "entity.shop.orders"