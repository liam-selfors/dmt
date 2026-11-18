# hotdocs-criterion: sha256:34fdcb90f684f6153b3c509fdefbfec4344b53e471528ffae0a90cf5c283f62f
import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _messages(issues):
    return [field(issue, "message") for issue in issues]


def _customer():
    return {
        "name": "customer",
        "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "region_id", "type": "integer"},
        ],
    }


def _sources():
    return [
        {
            "name": "erp",
            "schema": "erp",
            "tables": [
                {
                    "name": "regions",
                    "columns": [{"name": "id", "type": "integer"}],
                    "primary_key": ["id"],
                }
            ],
        }
    ]


def _base():
    return {
        "version": 1,
        "entities": [
            _customer(),
            {
                "name": "orders",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    {"name": "customer_id", "type": "integer"},
                ],
            },
        ],
        "sources": _sources(),
    }


def _doc_version_2():
    doc = _base()
    doc["version"] = 2
    return doc


def _doc_missing_name():
    doc = _base()
    doc["entities"].append(
        {"columns": [{"name": "id", "type": "integer"}]}
    )
    return doc


def _doc_bad_on_delete():
    doc = _base()
    doc["entities"][1]["foreign_keys"] = [
        {
            "columns": ["customer_id"],
            "references": "ref('customer')",
            "on_delete": "explode",
        }
    ]
    return doc


def _doc_bad_name():
    doc = _base()
    doc["entities"].append(
        {"name": "9x", "columns": [{"name": "id", "type": "integer"}]}
    )
    return doc


def _doc_bad_reference():
    doc = _base()
    doc["entities"][1]["columns"][1]["references"] = "ref(customer)"
    return doc


def _doc_valid_source_reference():
    doc = _base()
    doc["entities"][0]["columns"][1]["references"] = 'source("erp", "regions")'
    return doc


def test_ac_sch_004_messages_name_violated_rule():
    issues_version = model_schema.validate(_doc_version_2())
    msgs = _messages(issues_version)
    assert "version must be 1" in msgs, msgs

    issues_missing = model_schema.validate(_doc_missing_name())
    msgs = _messages(issues_missing)
    assert "missing required key name" in msgs, msgs

    issues_on_delete = model_schema.validate(_doc_bad_on_delete())
    msgs = _messages(issues_on_delete)
    assert any(
        m.startswith("must be one of") and "cascade" in m for m in msgs
    ), msgs

    issues_name = model_schema.validate(_doc_bad_name())
    msgs = _messages(issues_name)
    assert "invalid name 9x" in msgs, msgs

    issues_ref = model_schema.validate(_doc_bad_reference())
    msgs = _messages(issues_ref)
    assert "invalid reference ref(customer)" in msgs, msgs

    issues_valid = model_schema.validate(_doc_valid_source_reference())
    assert list(issues_valid) == [], _messages(issues_valid)


def test_ac_sch_004_base_document_is_valid():
    issues = model_schema.validate(copy.deepcopy(_base()))
    assert list(issues) == [], _messages(issues)