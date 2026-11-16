import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def _make_column(name, type_, nullable, description):
    return manifest_types.Column(
        name=name,
        type=type_,
        nullable=nullable,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _make_node():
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
        tags=["core"],
        owner=None,
        meta={},
        columns=[
            _make_column("order_id", "bigint", False, "Order identifier"),
            _make_column("customer_id", "bigint", False, "Customer identifier"),
            _make_column("amount", "decimal(12,2)", True, "Order amount"),
        ],
        primary_key=manifest_types.KeyConstraint(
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


def test_node_checksum_ignores_original_file_path_but_not_column_description():
    node_a = _make_node()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/elsewhere/orders_moved.yml"

    node_c = copy.deepcopy(node_a)
    node_c.columns[1].description = "A different customer identifier description"

    # Sanity: the fixtures differ as intended.
    assert node_b.original_file_path != node_a.original_file_path
    assert node_c.columns[1].description != node_a.columns[1].description

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a
    assert checksum_c != checksum_b