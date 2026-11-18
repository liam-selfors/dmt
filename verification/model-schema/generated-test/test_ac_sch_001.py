# hotdocs-criterion: sha256:6673b1346f0155a678d70ed67749250a1f4f002939d53bbc805571d4a950786b
"""AC-SCH-001 (covers R-SCH-001): json_schema() is a valid Draft 2020-12 schema
with the stated $schema and $id, and validate() accepts a minimal valid document
whose physical and meta values are free-form."""

import copy

import jsonschema

import model_schema


EXPECTED_SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"
EXPECTED_ID = "https://dmt.dev/schemas/model-file/v1.json"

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


def test_ac_sch_001_json_schema_is_valid_and_document_validates():
    schema = model_schema.json_schema()
    assert isinstance(schema, dict)

    # check_schema raises nothing
    jsonschema.Draft202012Validator.check_schema(schema)

    # the schema has the stated $schema and $id
    assert schema["$schema"] == EXPECTED_SCHEMA_URI
    assert schema["$id"] == EXPECTED_ID

    # validate returns an empty list on the document
    document = copy.deepcopy(DOCUMENT)
    issues = model_schema.validate(document)
    assert isinstance(issues, list)
    assert issues == []


def test_ac_sch_001_document_also_valid_under_returned_schema():
    schema = model_schema.json_schema()
    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(copy.deepcopy(DOCUMENT)))
    assert errors == [], [e.message for e in errors]