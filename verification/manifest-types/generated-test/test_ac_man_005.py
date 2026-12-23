# hotdocs-criterion: sha256:27fceb7659ab3848dc2bb1f7b80b19e80acd323c6157a14a5f86a3fcbfe690b6
import manifest_types


def make_node(name, schema, database=None, unique_id="entity.shop.orders"):
    return manifest_types.Node(
        unique_id=unique_id,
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


def test_relation_key_lowercases_schema_and_name_without_database():
    node = make_node(name="Orders", schema="Core")
    assert manifest_types.relation_key(node) == "core.orders"


def test_relation_key_prefixes_lowercased_database_when_set():
    node = make_node(name="Orders", schema="Core", database="DW")
    assert manifest_types.relation_key(node) == "dw.core.orders"


def test_relation_key_both_results():
    plain = make_node(name="Orders", schema="Core")
    with_db = make_node(name="Orders", schema="Core", database="DW")
    results = [manifest_types.relation_key(plain), manifest_types.relation_key(with_db)]
    assert results == ["core.orders", "dw.core.orders"]