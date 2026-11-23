# hotdocs-criterion: sha256:9fb7dac4046087d4741973483e35e446d4aff68cd3c9ce3f3dded47387d86f4c
import manifest_types


def make_node(database, schema, name):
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
    without_db = make_node(None, "Core", "Orders")
    with_db = make_node("DW", "Core", "Orders")

    key_without_db = manifest_types.relation_key(without_db)
    key_with_db = manifest_types.relation_key(with_db)

    assert key_without_db == "core.orders"
    assert key_with_db == "dw.core.orders"