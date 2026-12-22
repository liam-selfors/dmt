# hotdocs-criterion: sha256:f8dada09d7acc323ed51627ed3ff3c394ff19ffb7387de1bf8317f13a0a6a7d8
import copy
import re

import manifest_types


CHECKSUM_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_node_a():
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
            description="Customer who placed the order",
        ),
        manifest_types.Column(
            name="amount",
            type="decimal(12,2)",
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
        description="Customer orders",
        subject_area=None,
        tags=["sales"],
        owner=None,
        meta={"team": "commerce"},
        columns=columns,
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


def test_ac_man_004_checksum_ignores_original_file_path_only():
    node_a = _make_node_a()

    node_b = copy.deepcopy(node_a)
    node_b.original_file_path = "models/sub/other_orders.yml"
    assert field(node_b, "original_file_path") != field(node_a, "original_file_path")

    node_c = copy.deepcopy(node_a)
    col = node_c.columns[1]
    col.description = "A different description"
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


def test_ac_man_004_checksum_is_deterministic():
    node_a = _make_node_a()
    first = manifest_types.node_checksum(node_a)
    second = manifest_types.node_checksum(copy.deepcopy(node_a))
    assert first == second
    assert CHECKSUM_RE.match(first), first