# hotdocs-criterion: sha256:9d955ee892accd0a4bf8c737729580fdd2cb573b33db100fb47ee492452ba4c8
import copy

import jsonschema

import model_schema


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


def test_ac_sch_001_json_schema_is_valid_draft_2020_12_and_accepts_document():
    schema = model_schema.json_schema()
    assert isinstance(schema, dict)

    # check_schema raises nothing
    jsonschema.Draft202012Validator.check_schema(schema)

    # the schema has the stated $schema and $id
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"

    # validate returns an empty list on the document
    issues = model_schema.validate(copy.deepcopy(DOCUMENT))
    assert isinstance(issues, list)
    assert issues == []


def test_ac_sch_001_document_also_valid_against_returned_schema():
    schema = model_schema.json_schema()
    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(copy.deepcopy(DOCUMENT)))
    assert errors == [], [e.message for e in errors]