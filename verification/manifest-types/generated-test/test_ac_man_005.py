# hotdocs-criterion: sha256:a51cb478cfe2c6131758d664549a8eb8f138db8a0f042372f8e6214a7a3dcc9f
"""AC-MAN-005: relation_key lowercases "<schema>.<name>", prefixed by "<database>." when set."""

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


def test_relation_key_without_database():
    node = make_node(None, "Core", "Orders")
    assert manifest_types.relation_key(node) == "core.orders"


def test_relation_key_with_database():
    node = make_node("DW", "Core", "Orders")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_relation_key_both_results():
    first = make_node(None, "Core", "Orders")
    second = make_node("DW", "Core", "Orders")
    results = [manifest_types.relation_key(first), manifest_types.relation_key(second)]
    assert results == ["core.orders", "dw.core.orders"]