# hotdocs-criterion: sha256:b4d506674e3bb2039f1d4b3195028d6c2ad92f920199d5bf5fae8fef123c3177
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

    # validate returns an empty list for the document
    issues = model_schema.validate(copy.deepcopy(DOCUMENT))
    assert isinstance(issues, list)
    assert issues == []