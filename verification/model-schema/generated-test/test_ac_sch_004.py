# hotdocs-criterion: sha256:e6e925e5dc25978c728ef885600cf88eacc5fde60d6a1a7d5b2e6932e274b1aa
import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "sources": [
            {
                "name": "erp",
                "schema": "erp",
                "tables": [
                    {"name": "regions", "columns": []},
                ],
            }
        ],
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "id", "type": "integer"},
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
    }


def messages_of(issues):
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def test_version_other_than_1():
    doc = base_document()
    doc["version"] = 2
    messages = messages_of(model_schema.validate(doc))
    assert "version must be 1" in messages, messages


def test_entity_missing_name():
    doc = base_document()
    del doc["entities"][1]["name"]
    messages = messages_of(model_schema.validate(doc))
    assert "missing required key name" in messages, messages


def test_foreign_key_on_delete_outside_enumeration():
    doc = base_document()
    doc["entities"][1]["foreign_keys"] = [
        {
            "columns": ["customer_id"],
            "references": "ref('customer')",
            "on_delete": "explode",
        }
    ]
    messages = messages_of(model_schema.validate(doc))
    matching = [
        m for m in messages
        if isinstance(m, str) and m.startswith("must be one of") and "cascade" in m
    ]
    assert matching, messages


def test_invalid_entity_name():
    doc = base_document()
    doc["entities"][1]["name"] = "9x"
    messages = messages_of(model_schema.validate(doc))
    assert "invalid name 9x" in messages, messages


def test_invalid_reference_expression():
    doc = base_document()
    doc["entities"][1]["columns"][1]["references"] = "ref(customer)"
    messages = messages_of(model_schema.validate(doc))
    assert "invalid reference ref(customer)" in messages, messages


def test_source_reference_with_double_quotes_is_valid():
    doc = base_document()
    doc["entities"][1]["columns"].append(
        {
            "name": "region_id",
            "type": "integer",
            "references": 'source("erp", "regions")',
        }
    )
    issues = model_schema.validate(copy.deepcopy(doc))
    assert issues == [], messages_of(issues)