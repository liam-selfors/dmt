# hotdocs-criterion: sha256:12428c6959ca51c3140215fccdf700a44ee8b8d3296380c0b0c0b0e3002d04c5
"""AC-SCH-001: json_schema() is a valid Draft 2020-12 schema with the stated
$schema and $id, and validate() accepts a document whose physical and meta
values hold arbitrary keys."""

import jsonschema

import model_schema


SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "https://dmt.dev/schemas/model-file/v1.json"

DOCUMENT = {
    "version": 1,
    "entities": [
        {
            "name": "c",
            "columns": [{"name": "id", "type": "bigint"}],
            "physical": {"snowflake": {"anything": 1}},
            "meta": {"k": [1]},
        }
    ],
}


def test_ac_sch_001_json_schema_checks_and_document_validates():
    schema = model_schema.json_schema()
    assert isinstance(schema, dict)

    # check_schema raises nothing
    jsonschema.Draft202012Validator.check_schema(schema)

    # the schema has the stated $schema and $id
    assert schema.get("$schema") == SCHEMA_URI
    assert schema.get("$id") == SCHEMA_ID

    # validate returns an empty list
    issues = model_schema.validate(DOCUMENT)
    assert isinstance(issues, list)
    assert issues == []