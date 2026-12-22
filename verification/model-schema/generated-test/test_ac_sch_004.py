# hotdocs-criterion: sha256:df1ff2bf0225d788e362ec1efc5f4487f9382776d732943d8fafa76eb97ef455
"""AC-SCH-004: schema issue messages name the violated rule plainly."""

import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _base():
    return {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "customer_id", "type": "integer"},
                ],
            }
        ],
    }


def _messages(data):
    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def test_base_document_is_valid():
    assert _messages(_base()) == []


def test_version_2_reports_version_must_be_1():
    doc = _base()
    doc["version"] = 2
    messages = _messages(doc)
    assert "version must be 1" in messages, messages


def test_entity_missing_name_reports_missing_required_key():
    doc = _base()
    del doc["entities"][0]["name"]
    messages = _messages(doc)
    assert "missing required key name" in messages, messages


def test_foreign_key_on_delete_outside_enumeration():
    doc = _base()
    doc["entities"][0]["foreign_keys"] = [
        {
            "columns": ["customer_id"],
            "references": "ref('customer')",
            "on_delete": "explode",
        }
    ]
    messages = _messages(doc)
    matching = [
        m for m in messages if m.startswith("must be one of") and "cascade" in m
    ]
    assert matching, messages


def test_invalid_entity_name_reports_invalid_name():
    doc = _base()
    doc["entities"][0]["name"] = "9x"
    messages = _messages(doc)
    assert "invalid name 9x" in messages, messages


def test_unquoted_ref_reports_invalid_reference():
    doc = _base()
    doc["entities"][0]["columns"][1]["references"] = "ref(customer)"
    messages = _messages(doc)
    assert "invalid reference ref(customer)" in messages, messages


def test_double_quoted_source_reference_reports_no_issues():
    doc = _base()
    doc["entities"][0]["columns"][1]["references"] = 'source("erp", "regions")'
    original = copy.deepcopy(doc)
    issues = model_schema.validate(doc)
    assert issues == [], [field(i, "message") for i in issues]
    assert doc == original