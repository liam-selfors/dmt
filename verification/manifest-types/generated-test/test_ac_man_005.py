# hotdocs-criterion: sha256:6608e4820f92070626520c118ae5e01bf62a9c77747c8d9d1c9a22a1efe89828
import manifest_types


def make_node(name, schema, database=None):
    return manifest_types.Node(
        unique_id="entity.shop." + name.lower(),
        resource_type="entity",
        package="shop",
        name=name,
        database=database,
        schema=schema,
    )


def test_ac_man_005_relation_key_without_database():
    node = make_node("Orders", "Core")
    assert manifest_types.relation_key(node) == "core.orders"


def test_ac_man_005_relation_key_with_database():
    node = make_node("Orders", "Core", database="DW")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_ac_man_005_relation_key_both_results():
    without_db = make_node("Orders", "Core")
    with_db = make_node("Orders", "Core", database="DW")
    results = [
        manifest_types.relation_key(without_db),
        manifest_types.relation_key(with_db),
    ]
    assert results == ["core.orders", "dw.core.orders"]