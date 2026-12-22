# hotdocs-criterion: sha256:35db2a9ff84acff8d305bde39e25bad71be5e0e9690b6ec3b1e99eba88e8b458
"""AC-MAN-001: a manifest round-trips through manifest_to_dict / manifest_from_dict."""

import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_manifest():
    customer = manifest_types.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            manifest_types.Column(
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
        ],
        primary_key=manifest_types.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/customer.yml",
    )

    orders = manifest_types.Node(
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
            manifest_types.Column(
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
            manifest_types.Column(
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
            manifest_types.Column(
                name="status",
                type="text",
                nullable=True,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=["a", "b"],
                meta={"x": 1},
                renamed_from=None,
            ),
            manifest_types.Column(
                name="amount",
                type="decimal(18,2)",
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
        ],
        primary_key=manifest_types.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[
            manifest_types.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            ),
        ],
        checks=[
            manifest_types.Check(
                name="ck_orders_1", expression="amount >= 0", enforcement="auto"
            ),
        ],
        indexes=[
            manifest_types.Index(
                name="ix_orders_customer_id", columns=["customer_id"], unique=False
            ),
        ],
        physical={},
        grants=[manifest_types.Grant(privilege="select", to=["analyst"])],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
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

    d = manifest_types.manifest_to_dict(m)
    assert isinstance(d, dict)

    result = manifest_types.manifest_from_dict(d)

    # The result equals m.
    assert result == m

    # Its nodes are Node instances.
    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    # Its foreign key is a ForeignKey instance.
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    # json.dumps(manifest_to_dict(m)) succeeds.
    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)