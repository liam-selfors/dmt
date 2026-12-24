# hotdocs-criterion: sha256:df9c636546a13f3b8e36a284c272c78d3d0ed54cf9a46aca26a969b366dea74a
import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_manifest():
    mt = manifest_types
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
            mt.Column(
                name="status",
                type="varchar",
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
            mt.Column(
                name="amount",
                type="bigint",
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
            ),
        ],
        checks=[
            mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto"),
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
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def test_manifest_round_trips_through_dict():
    m = build_manifest()

    result = manifest_types.manifest_from_dict(manifest_types.manifest_to_dict(m))

    assert result == m

    nodes = field(result, "nodes")
    assert len(nodes) == 2
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    customer = nodes["entity.shop.customer"]
    assert isinstance(field(customer, "primary_key"), manifest_types.KeyConstraint)

    json.dumps(manifest_types.manifest_to_dict(m))