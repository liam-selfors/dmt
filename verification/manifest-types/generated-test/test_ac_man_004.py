# hotdocs-criterion: sha256:c684f38fd717c6195b5b64b1c816847138c96a8f2e168737536e5f34750a4ade
import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node():
    col_id = manifest_types.Column(
        name="order_id",
        type="bigint",
        nullable=False,
        description="Order identifier",
    )
    col_amount = manifest_types.Column(
        name="amount",
        type="decimal(18,2)",
        nullable=True,
        description="Order amount",
    )
    return manifest_types.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description="Customer orders",
        columns=[col_id, col_amount],
        primary_key=manifest_types.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        original_file_path="models/orders.yml",
    )


def test_ac_man_004_checksum_ignores_original_file_path_only():
    node_a = make_node()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/subdir/other_orders.yml"
    assert node_b != node_a

    node_c = copy.deepcopy(node_a)
    node_c.columns[1].description = "Order amount in USD"
    assert node_c != node_a
    assert field(node_c.columns[1], "description") != field(
        node_a.columns[1], "description"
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