# hotdocs-criterion: sha256:739754197e0a5e46f48b66f92148f6aa6e14421952280c3464da63cba59b16b5
"""AC-SCH-010: column default may be a string, number, boolean or {sql: string} (R-SCH-007)."""

import model_schema

DEFAULT_PTR = "/entities/0/columns/0/default"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_doc(default):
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
    result = model_schema.validate(make_doc(default))
    return [(field(i, "pointer"), field(i, "message")) for i in result]


def test_valid_defaults_give_no_issues():
    for default in ["x", 0, 1.5, False, {"sql": "now()"}]:
        assert issues_of(default) == [], default


def test_list_default_gives_exactly_one_issue():
    assert issues_of([1]) == [
        (DEFAULT_PTR, "must be a string, a number, a boolean or a mapping")
    ]


def test_non_string_sql_gives_must_be_a_string():
    issues = issues_of({"sql": 1})
    assert (DEFAULT_PTR + "/sql", "must be a string") in issues
    for pointer, _ in issues:
        assert pointer.startswith(DEFAULT_PTR)


def test_empty_mapping_gives_missing_required_key_sql():
    issues = issues_of({})
    assert (DEFAULT_PTR, "missing required key sql") in issues
    for pointer, _ in issues:
        assert pointer.startswith(DEFAULT_PTR)


def test_extra_key_gives_unknown_key():
    issues = issues_of({"sql": "a", "kind": "b"})
    messages = [m for _, m in issues]
    assert "unknown key kind" in messages
    assert (DEFAULT_PTR + "/kind", "unknown key kind") in issues
    for pointer, _ in issues:
        assert pointer.startswith(DEFAULT_PTR)


def test_json_schema_id():
    schema = model_schema.json_schema()
    assert schema["$id"] == "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"