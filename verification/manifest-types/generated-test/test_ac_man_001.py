import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_manifest():
    mt = manifest_types

    customer = mt.Node(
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
        ],
        primary_key=mt.KeyConstraint(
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

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders",
        subject_area=None,
        tags=["finance"],
        owner=None,
        meta={},
        columns=[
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
                name="status",
                type="varchar(10)",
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
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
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
            mt.Check(name="ck_orders_1", expression="order_id >= 0", enforcement="auto")
        ],
        indexes=[
            mt.Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
        ],
        physical={},
        grants=[mt.Grant(privilege="select", to=["analyst"])],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000001",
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


def test_manifest_round_trip_rebuilds_dataclasses_and_is_json_serializable():
    m = _build_manifest()

    d = manifest_types.manifest_to_dict(m)
    assert isinstance(d, dict)

    # json.dumps must succeed on the plain-JSON dict
    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)

    result = manifest_types.manifest_from_dict(d)

    assert result == m
    assert isinstance(result, manifest_types.Manifest)

    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    # nested constraints rebuilt as their dataclasses too
    assert isinstance(field(orders, "primary_key"), manifest_types.KeyConstraint)
    assert isinstance(field(orders, "checks")[0], manifest_types.Check)
    assert isinstance(field(orders, "indexes")[0], manifest_types.Index)
    assert isinstance(field(orders, "grants")[0], manifest_types.Grant)
    cols = field(orders, "columns")
    assert all(isinstance(c, manifest_types.Column) for c in cols)
    status = cols[2]
    assert field(status, "accepted_values") == ["a", "b"]
    assert field(status, "meta") == {"x": 1}