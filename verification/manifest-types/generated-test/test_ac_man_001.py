# hotdocs-criterion: sha256:079fed64d4fdea038934f3985b7014f165aaecc6ae35fb1011dd3b7d97fed6fa
import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_manifest():
    mt = manifest_types

    customer_columns = [
        mt.Column(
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
        ),
        mt.Column(
            name="status",
            type="text",
            nullable=True,
            default=None,
            identity=False,
            description="customer status",
            classification=None,
            tags=["core"],
            accepted_values=["a", "b"],
            meta={"x": 1},
            renamed_from=None,
        ),
    ]

    customer = mt.Node(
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
        columns=customer_columns,
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[mt.Grant(privilege="select", to=["analyst"])],
        renamed_from=None,
        original_file_path="models/customer.yml",
    )

    orders_columns = [
        mt.Column(
            name="order_id",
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
        ),
        mt.Column(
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
        ),
        mt.Column(
            name="amount",
            type="decimal(10,2)",
            nullable=True,
            default=None,
            identity=False,
            description="",
            classification=None,
            tags=[],
            accepted_values=None,
            meta={},
            renamed_from=None,
        ),
    ]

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
        columns=orders_columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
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
        indexes=[
            mt.Index(
                name="ix_orders_customer_id", columns=["customer_id"], unique=False
            )
        ],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def test_ac_man_001_round_trip():
    m = build_manifest()

    result = manifest_types.manifest_from_dict(manifest_types.manifest_to_dict(m))

    assert isinstance(result, manifest_types.Manifest)
    assert result == m

    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    checks = field(orders, "checks")
    assert len(checks) == 1
    assert isinstance(checks[0], manifest_types.Check)
    indexes = field(orders, "indexes")
    assert len(indexes) == 1
    assert isinstance(indexes[0], manifest_types.Index)

    customer = nodes["entity.shop.customer"]
    assert isinstance(field(customer, "primary_key"), manifest_types.KeyConstraint)
    grants = field(customer, "grants")
    assert len(grants) == 1
    assert isinstance(grants[0], manifest_types.Grant)
    for col in field(customer, "columns"):
        assert isinstance(col, manifest_types.Column)
    status = field(customer, "columns")[1]
    assert field(status, "accepted_values") == ["a", "b"]
    assert field(status, "meta") == {"x": 1}

    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)