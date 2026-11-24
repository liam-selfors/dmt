# hotdocs-criterion: sha256:4cce55bcc4c449c1673da24869e50266976a95f1013fcab58ba13c54750c909f
import manifest_types


def _make_node(database, schema, name):
    return manifest_types.Node(
        unique_id="entity.shop." + name.lower(),
        resource_type="entity",
        package="shop",
        name=name,
        database=database,
        schema=schema,
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_ac_man_005_relation_key_lowercased_with_optional_database():
    node_without_db = _make_node(None, "Core", "Orders")
    node_with_db = _make_node("DW", "Core", "Orders")

    key_without_db = manifest_types.relation_key(node_without_db)
    key_with_db = manifest_types.relation_key(node_with_db)

    assert key_without_db == "core.orders"
    assert key_with_db == "dw.core.orders"