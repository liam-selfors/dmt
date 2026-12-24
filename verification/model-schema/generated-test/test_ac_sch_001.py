# hotdocs-criterion: sha256:b6e008da61d1cf7261e7e111eb606108ce1deec7dff93d44f17f7a0a86ec9796
import jsonschema

import model_schema


SCHEMA_URI = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"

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


def test_ac_sch_001_json_schema_is_valid_draft_2020_12_and_document_validates():
    schema = model_schema.json_schema()
    assert isinstance(schema, dict)

    # check_schema raises nothing
    jsonschema.Draft202012Validator.check_schema(schema)

    # the schema has the stated $schema and $id
    assert schema["$schema"] == SCHEMA_URI
    assert schema["$id"] == SCHEMA_ID

    # validate returns an empty list on the document
    issues = model_schema.validate(DOCUMENT)
    assert isinstance(issues, list)
    assert issues == []


def test_ac_sch_001_schema_itself_accepts_document():
    schema = model_schema.json_schema()
    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(DOCUMENT))
    assert errors == [], [e.message for e in errors]