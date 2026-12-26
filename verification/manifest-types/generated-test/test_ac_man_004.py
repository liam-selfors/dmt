# hotdocs-criterion: sha256:68585abd655ee676385705522652b4a738b985ede1fbab734bb503c86cf525d4
import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node_a():
    Column = manifest_types.Column
    Node = manifest_types.Node
    KeyConstraint = manifest_types.KeyConstraint
    columns = [
        Column(
            name="order_id",
            type="bigint",
            nullable=False,
            description="The order identifier",
        ),
        Column(
            name="customer_id",
            type="bigint",
            nullable=False,
            description="The customer who placed the order",
        ),
        Column(
            name="amount",
            type="decimal(12,2)",
            nullable=True,
            description="Order amount",
        ),
    ]
    return Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders placed by customers",
        subject_area=None,
        tags=["sales"],
        owner=None,
        meta={},
        columns=columns,
        primary_key=KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_ac_man_004_node_checksum_ignores_only_original_file_path():
    node_a = make_node_a()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/other/place/orders_moved.yml"
    assert field(node_b, "original_file_path") != field(node_a, "original_file_path")

    node_c = copy.deepcopy(node_a)
    col = field(node_c, "columns")[1]
    col.description = "A different description of the customer column"
    assert field(field(node_c, "columns")[1], "description") != field(
        field(node_a, "columns")[1], "description"
    )

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a
    assert checksum_c != checksum_b