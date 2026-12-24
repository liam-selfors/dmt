# hotdocs-criterion: sha256:c06336cd7f494f7af040f9da6b053d875d6fe472cb42fe9f66a78673679cc408
import manifest_types


def _make_node(name, schema, database=None):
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


def test_ac_man_005_relation_key_lowercased_with_optional_database():
    without_db = _make_node("Orders", "Core")
    with_db = _make_node("Orders", "Core", database="DW")

    assert manifest_types.relation_key(without_db) == "core.orders"
    assert manifest_types.relation_key(with_db) == "dw.core.orders"