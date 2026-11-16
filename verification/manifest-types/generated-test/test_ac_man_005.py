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


def test_relation_key_lowercases_and_prefixes_database_when_set():
    without_db = _make_node(None, "Core", "Orders")
    with_db = _make_node("DW", "Core", "Orders")

    result_without_db = manifest_types.relation_key(without_db)
    result_with_db = manifest_types.relation_key(with_db)

    assert result_without_db == "core.orders"
    assert result_with_db == "dw.core.orders"