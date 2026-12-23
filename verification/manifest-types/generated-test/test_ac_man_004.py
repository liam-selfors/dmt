# hotdocs-criterion: sha256:763a404156d31277e93ab2e5c9560fb7b46e4008131098c034b8b893153b7c25
import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def make_column(name, type_, description):
    return manifest_types.Column(
        name=name,
        type=type_,
        nullable=False,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def make_node():
    pk = manifest_types.KeyConstraint(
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
        description="Customer orders",
        subject_area=None,
        tags=["sales"],
        owner=None,
        meta={},
        columns=[
            make_column("order_id", "bigint", "Order identifier"),
            make_column("customer_id", "bigint", "Customer reference"),
        ],
        primary_key=pk,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_ac_man_004_node_checksum_ignores_original_file_path_only():
    node_a = make_node()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/other/orders_moved.yml"

    node_c = copy.deepcopy(node_a)
    node_c.columns[1].description = "A different customer description"

    # Sanity: the fixtures differ the way the criterion says.
    assert node_a != node_b
    assert node_a != node_c
    assert node_a.original_file_path == node_c.original_file_path

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a

    # Deterministic: calling again yields the same value.
    assert manifest_types.node_checksum(node_a) == checksum_a