# hotdocs-criterion: sha256:159380f79eea575952bf2e65e0d3d1f52fc4f7b5742428adad4a33934f307f8d
"""AC-MAN-004: node_checksum ignores original_file_path but reflects any other change."""

import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def make_node_a():
    columns = [
        manifest_types.Column(
            name="customer_id",
            type="bigint",
            nullable=False,
            description="The customer who placed the order",
        ),
        manifest_types.Column(
            name="amount",
            type="decimal(18,2)",
            nullable=True,
            description="Order amount",
        ),
    ]
    return manifest_types.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders table",
        columns=columns,
        primary_key=manifest_types.KeyConstraint(
            name="pk_orders", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path="models/orders.yml",
    )


def test_ac_man_004_checksum_ignores_original_file_path_only():
    node_a = make_node_a()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/elsewhere/orders_moved.yml"

    node_c = copy.deepcopy(node_a)
    node_c.columns[1].description = "Order amount in euros"

    # Sanity: the fixtures differ exactly as the criterion describes.
    assert node_b.original_file_path != node_a.original_file_path
    assert node_c.columns[1].description != node_a.columns[1].description
    assert node_c.original_file_path == node_a.original_file_path

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a
    assert checksum_c != checksum_b