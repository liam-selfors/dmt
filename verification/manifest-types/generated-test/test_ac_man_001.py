# hotdocs-criterion: sha256:7feecb67ddc43212d314c0286bb6decb057e5061fd3db71eaa851dca3f733476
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
        description="",
        subject_area=None,
        tags=["sales"],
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
                type="text",
                nullable=True,
                default=None,
                identity=False,
                description="Order status",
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
            ),
        ],
        checks=[
            mt.Check(
                name="ck_orders_1", expression="order_id >= 0", enforcement="auto"
            ),
        ],
        indexes=[
            mt.Index(
                name="ix_orders_customer_id", columns=["customer_id"], unique=False
            ),
        ],
        physical={},
        grants=[mt.Grant(privilege="select", to=["analyst"])],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def test_ac_man_001_round_trip_rebuilds_dataclasses_and_is_json_serializable():
    m = _build_manifest()

    d = manifest_types.manifest_to_dict(m)
    result = manifest_types.manifest_from_dict(d)

    # The round trip yields an equal manifest.
    assert result == m

    # Nodes are rebuilt as Node instances.
    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    # The foreign key is rebuilt as a ForeignKey instance.
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)
    assert field(fks[0], "ref_unique_id") == "entity.shop.customer"

    # Other nested constraints are rebuilt as their dataclasses too.
    assert isinstance(field(orders, "primary_key"), manifest_types.KeyConstraint)
    assert isinstance(field(orders, "checks")[0], manifest_types.Check)
    assert isinstance(field(orders, "indexes")[0], manifest_types.Index)
    assert isinstance(field(orders, "grants")[0], manifest_types.Grant)
    status_col = field(orders, "columns")[2]
    assert isinstance(status_col, manifest_types.Column)
    assert field(status_col, "accepted_values") == ["a", "b"]
    assert field(status_col, "meta") == {"x": 1}

    # The serialized form is plain JSON.
    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)