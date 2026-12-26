# hotdocs-criterion: sha256:598e758416dff26c843b95888f212823d28a2a39be35e67ca3be382ed18e5539
"""AC-SCH-010: column default values (R-SCH-007)."""

import model_schema


DEFAULT_POINTER = "/entities/0/columns/0/default"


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
    issues = model_schema.validate(model_with_default(default))
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


def test_accepted_defaults_give_no_issues():
    for default in ["x", 0, 1.5, False, {"sql": "now()"}, None]:
        assert issues_of(default) == [], repr(default)


def test_list_default_gives_exactly_one_issue():
    assert issues_of([1]) == [
        (DEFAULT_POINTER, "must be a string, a number, a boolean or a mapping")
    ]


def test_sql_not_a_string():
    issues = issues_of({"sql": 1})
    assert (DEFAULT_POINTER + "/sql", "must be a string") in issues


def test_missing_sql_key():
    issues = issues_of({})
    assert (DEFAULT_POINTER, "missing required key sql") in issues


def test_unknown_key_in_default_mapping():
    issues = issues_of({"sql": "a", "kind": "b"})
    assert any(message == "unknown key kind" for _, message in issues), issues
    assert (DEFAULT_POINTER + "/kind", "unknown key kind") in issues


def test_json_schema_id():
    assert model_schema.json_schema()["$id"] == (
        "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"
    )