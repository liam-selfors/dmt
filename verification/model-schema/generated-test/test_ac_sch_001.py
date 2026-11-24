# hotdocs-criterion: sha256:f8ef9b5f16778c534da17fdc35623adb0e82a7b760867e6682b309291522e4a0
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


def test_ac_sch_001_json_schema_is_valid_draft_2020_12_and_document_validates():
    schema = model_schema.json_schema()
    assert isinstance(schema, dict)

    # check_schema raises nothing
    jsonschema.Draft202012Validator.check_schema(schema)

    # the schema has the stated $schema and $id
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == "https://dmt.dev/schemas/model-file/v1.json"

    # validate returns an empty list
    result = model_schema.validate(copy.deepcopy(DOCUMENT))
    assert isinstance(result, list)
    assert result == []


def test_ac_sch_001_schema_itself_accepts_document():
    schema = model_schema.json_schema()
    validator = jsonschema.Draft202012Validator(schema)
    errors = list(validator.iter_errors(copy.deepcopy(DOCUMENT)))
    assert errors == []


def test_ac_sch_001_json_schema_returns_new_dict_each_call():
    first = model_schema.json_schema()
    second = model_schema.json_schema()
    assert first is not second
    assert first == second