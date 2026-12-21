# hotdocs-criterion: sha256:754b1183b5764825c94b535015648f2f4130dd404e06ac9e07c95dba300df9cb
"""AC-SCH-001: json_schema() is a valid Draft 2020-12 schema with the stated
$schema and $id, and validate() accepts a minimal valid model file whose
`physical` and `meta` values hold arbitrary content."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_sch_001_json_schema_checks_and_document_validates():
    schema = model_schema.json_schema()

    assert isinstance(schema, dict)

    # check_schema raises nothing
    jsonschema.Draft202012Validator.check_schema(schema)

    # the schema has the stated $schema and $id
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == "https://dmt.dev/schemas/model-file/v1.json"

    # validate returns an empty list
    document = copy.deepcopy(DOCUMENT)
    issues = model_schema.validate(document)
    assert isinstance(issues, list)
    described = [
        (field(issue, "pointer"), field(issue, "message")) for issue in issues
    ]
    assert issues == [], "unexpected issues: " + repr(described)