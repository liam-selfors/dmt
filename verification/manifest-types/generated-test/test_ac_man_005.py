# hotdocs-criterion: sha256:f98dd5aa75792705eeddfe2cdacdd315ac819e324d72ac970708638f2b6ed7be
"""AC-MAN-005: relation_key lowercases schema.name, prefixed by database when set."""

import manifest_types


def make_node(name, schema, database=None):
    return manifest_types.Node(
        unique_id="entity.shop." + name.lower(),
        resource_type="entity",
        package="shop",
        name=name,
        database=database,
        schema=schema,
        source_name=None,
        description="",
        original_file_path="models/orders.yml",
    )


def test_relation_key_without_database():
    node = make_node("Orders", "Core")
    assert manifest_types.relation_key(node) == "core.orders"


def test_relation_key_with_database():
    node = make_node("Orders", "Core", database="DW")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_relation_key_both_results():
    without_db = make_node("Orders", "Core")
    with_db = make_node("Orders", "Core", database="DW")
    results = [
        manifest_types.relation_key(without_db),
        manifest_types.relation_key(with_db),
    ]
    assert results == ["core.orders", "dw.core.orders"]