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


def test_relation_key_without_database_is_schema_dot_name_lowercased():
    node = _make_node(None, "Core", "Orders")
    assert manifest_types.relation_key(node) == "core.orders"


def test_relation_key_with_database_is_prefixed_and_lowercased():
    node = _make_node("DW", "Core", "Orders")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_relation_key_both_results():
    a = _make_node(None, "Core", "Orders")
    b = _make_node("DW", "Core", "Orders")
    results = [manifest_types.relation_key(a), manifest_types.relation_key(b)]
    assert results == ["core.orders", "dw.core.orders"]