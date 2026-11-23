# hotdocs-criterion: sha256:fdc4bad46dc2f0b953133edd4c9c98f47595febe28f779a9a31d1b154022e71f
import copy
import dataclasses
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def make_node_a():
    columns = [
        manifest_types.Column(
            name="order_id",
            type="bigint",
            nullable=False,
            description="Primary identifier of the order",
        ),
        manifest_types.Column(
            name="customer_id",
            type="bigint",
            nullable=False,
            description="The customer who placed the order",
        ),
    ]
    primary_key = manifest_types.KeyConstraint(
        name="pk_orders", columns=["order_id"], enforcement="auto"
    )
    return manifest_types.Node(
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
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_ac_man_004_checksum_ignores_original_file_path_only():
    node_a = make_node_a()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/other/place/orders_moved.yml"

    node_c = copy.deepcopy(node_a)
    new_columns = list(node_c.columns)
    new_columns[1] = dataclasses.replace(
        new_columns[1], description="A different column description"
    )
    node_c.columns = new_columns

    # Sanity: fixtures differ as the Given clause says
    assert node_b.original_file_path != node_a.original_file_path
    assert node_c.columns[1].description != node_a.columns[1].description
    assert node_c.original_file_path == node_a.original_file_path

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum