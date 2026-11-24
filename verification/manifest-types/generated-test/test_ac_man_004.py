# hotdocs-criterion: sha256:8391487f62d15e023ed0d32519e0348b2cad4a704b12a8cfcc252f0e4fcc4bac
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def make_column(name, type_, nullable, description):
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


def make_node(original_file_path, amount_description):
    columns = [
        make_column("order_id", "bigint", False, "Order identifier"),
        make_column("customer_id", "bigint", False, "Customer reference"),
        make_column("amount", "decimal(18,2)", True, amount_description),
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
        description="All orders",
        subject_area=None,
        tags=["finance"],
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
    node_a = make_node("models/orders.yml", "Order total amount")
    node_b = make_node("models/sub/other_orders.yml", "Order total amount")
    node_c = make_node("models/orders.yml", "Order total amount in USD")

    checksum_a = manifest_types.node_checksum(node_a)
    checksum_b = manifest_types.node_checksum(node_b)
    checksum_c = manifest_types.node_checksum(node_c)

    for checksum in (checksum_a, checksum_b, checksum_c):
        assert isinstance(checksum, str)
        assert CHECKSUM_RE.match(checksum), checksum

    assert checksum_a == checksum_b
    assert checksum_c != checksum_a
    assert checksum_c != checksum_b