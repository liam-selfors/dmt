# hotdocs-criterion: sha256:f98dd5aa75792705eeddfe2cdacdd315ac819e324d72ac970708638f2b6ed7be
"""AC-MAN-005: relation_key lowercases schema.name, prefixed by database when set."""

import manifest_types


def _node(**overrides):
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


def test_ac_man_005_relation_key_without_database():
    node = _node(schema="Core", name="Orders", database=None)
    assert manifest_types.relation_key(node) == "core.orders"


def test_ac_man_005_relation_key_with_database():
    node = _node(database="DW", schema="Core", name="Orders")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_ac_man_005_both_results_together():
    a = _node(schema="Core", name="Orders")
    b = _node(database="DW", schema="Core", name="Orders")
    results = [manifest_types.relation_key(a), manifest_types.relation_key(b)]
    assert results == ["core.orders", "dw.core.orders"]