# hotdocs-criterion: sha256:2b6d2c1f623bad75aa0d5c59eaef45caba97ad9862066a2b6217b3b5c6ef6dc9
"""AC-MAN-004: node_checksum ignores original_file_path and reflects every other difference."""

import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def _make_node(original_file_path, second_column_description):
    columns = [
        manifest_types.Column(
            name="order_id",
            type="bigint",
            nullable=False,
            description="Order identifier",
        ),
        manifest_types.Column(
            name="customer_id",
            type="bigint",
            nullable=False,
            description=second_column_description,
        ),
    ]
    primary_key = manifest_types.KeyConstraint(
        name="pk_orders",
        columns=["order_id"],
        enforcement="auto",
    )
    return manifest_types.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Customer orders",
        subject_area=None,
        tags=["sales"],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def test_ac_man_004_checksum_ignores_original_file_path_only():
    node_a = _make_node("models/orders.yml", "The ordering customer")
    node_b = _make_node("models/sales/orders_moved.yml", "The ordering customer")
    node_c = _make_node("models/orders.yml", "The customer who placed the order")

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a
    assert checksum_c != checksum_b