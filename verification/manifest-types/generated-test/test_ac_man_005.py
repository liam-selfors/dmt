# hotdocs-criterion: sha256:928cd18d3581cc4ff56f8cf984b49a1c0942025c17fe72c59fd68d428ab098e4
"""AC-MAN-005: relation_key lowercases schema.name, prefixed by database when set."""

import manifest_types


def make_node(**overrides):
    kwargs = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "Orders",
        "database": None,
        "schema": "Core",
        "original_file_path": "models/orders.yml",
    }
    kwargs.update(overrides)
    return manifest_types.Node(**kwargs)


def test_relation_key_without_database():
    node = make_node(schema="Core", name="Orders", database=None)
    assert manifest_types.relation_key(node) == "core.orders"


def test_relation_key_with_database():
    node = make_node(database="DW", schema="Core", name="Orders")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_relation_key_both_results():
    plain = make_node(schema="Core", name="Orders")
    with_db = make_node(database="DW", schema="Core", name="Orders")
    results = [manifest_types.relation_key(plain), manifest_types.relation_key(with_db)]
    assert results == ["core.orders", "dw.core.orders"]