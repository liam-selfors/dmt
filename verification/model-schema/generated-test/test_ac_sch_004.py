import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _messages(issues):
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def _base():
    return {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "region_code", "type": "string"},
                ],
                "primary_key": ["id"],
            },
            {
                "name": "orders",
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "customer_id", "type": "integer"},
                ],
                "primary_key": ["id"],
            },
        ],
        "sources": [
            {
                "name": "erp",
                "schema": "erp_raw",
                "tables": [
                    {
                        "name": "regions",
                        "columns": [{"name": "code", "type": "string"}],
                        "primary_key": ["code"],
                    }
                ],
            }
        ],
    }


def test_version_other_than_one():
    doc = _base()
    doc["version"] = 2
    msgs = _messages(model_schema.validate(doc))
    assert "version must be 1" in msgs, msgs


def test_entity_missing_name():
    doc = _base()
    del doc["entities"][0]["name"]
    msgs = _messages(model_schema.validate(doc))
    assert "missing required key name" in msgs, msgs


def test_foreign_key_on_delete_out_of_enumeration():
    doc = _base()
    doc["entities"][1]["foreign_keys"] = [
        {
            "columns": ["customer_id"],
            "references": "ref('customer')",
            "on_delete": "explode",
        }
    ]
    msgs = _messages(model_schema.validate(doc))
    matching = [
        m for m in msgs
        if isinstance(m, str) and m.startswith("must be one of") and "cascade" in m
    ]
    assert matching, msgs


def test_invalid_entity_name():
    doc = _base()
    doc["entities"][0]["name"] = "9x"
    msgs = _messages(model_schema.validate(doc))
    assert "invalid name 9x" in msgs, msgs


def test_invalid_column_reference():
    doc = _base()
    doc["entities"][1]["columns"][1]["references"] = "ref(customer)"
    msgs = _messages(model_schema.validate(doc))
    assert "invalid reference ref(customer)" in msgs, msgs


def test_valid_source_reference_reports_no_issues():
    doc = _base()
    doc["entities"][0]["columns"][1]["references"] = 'source("erp", "regions")'
    issues = model_schema.validate(copy.deepcopy(doc))
    assert isinstance(issues, list)
    assert issues == [], _messages(issues)