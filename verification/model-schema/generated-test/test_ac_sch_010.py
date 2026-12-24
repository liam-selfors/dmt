# hotdocs-criterion: sha256:11e49e7cc7da76fc76f7c4621c4fc6a2967f8cf701089d7410eb2cedf63d87d1
"""AC-SCH-010: column default accepts null, string, number, boolean or {sql: string}."""

import pytest

import model_schema


DEFAULT_PTR = "/entities/0/columns/0/default"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def model_with_default(default):
    return {
        "version": 1,
        "entities": [
            {
                "name": "t",
                "columns": [
                    {"name": "c", "type": "integer", "default": default},
                ],
            }
        ],
    }


def issues_of(default):
    result = model_schema.validate(model_with_default(default))
    return [(field(i, "pointer"), field(i, "message")) for i in result]


@pytest.mark.parametrize(
    "default",
    ["x", 0, 1.5, False, {"sql": "now()"}, None],
    ids=["string", "int", "float", "bool", "sql-mapping", "null"],
)
def test_valid_defaults_give_no_issues(default):
    assert issues_of(default) == []


def test_list_default_gives_exactly_one_issue():
    assert issues_of([1]) == [
        (DEFAULT_PTR, "must be a string, a number, a boolean or a mapping")
    ]


def test_sql_not_a_string():
    issues = issues_of({"sql": 1})
    assert (DEFAULT_PTR + "/sql", "must be a string") in issues
    assert all(p.startswith(DEFAULT_PTR) for p, _ in issues)


def test_empty_mapping_missing_sql():
    issues = issues_of({})
    assert any(m == "missing required key sql" for _, m in issues)
    assert (DEFAULT_PTR, "missing required key sql") in issues
    assert all(p.startswith(DEFAULT_PTR) for p, _ in issues)


def test_extra_key_unknown():
    issues = issues_of({"sql": "a", "kind": "b"})
    assert any(m == "unknown key kind" for _, m in issues)
    assert (DEFAULT_PTR + "/kind", "unknown key kind") in issues
    assert all(p.startswith(DEFAULT_PTR) for p, _ in issues)


def test_json_schema_id():
    schema = model_schema.json_schema()
    assert schema["$id"] == "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"