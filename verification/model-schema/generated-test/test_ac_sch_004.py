# hotdocs-criterion: sha256:2f8c9a290bb99f4ea79fddf58ed3890d01fb9f55fe5544343a2c86fe59f09deb
import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                ],
            },
            {
                "name": "orders",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    {"name": "customer_id", "type": "integer"},
                ],
            },
        ],
    }


def messages_of(issues):
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def test_base_document_is_valid():
    assert model_schema.validate(base_document()) == []


def test_version_other_than_1():
    doc = base_document()
    doc["version"] = 2
    msgs = messages_of(model_schema.validate(doc))
    assert "version must be 1" in msgs, msgs


def test_entity_missing_name():
    doc = base_document()
    del doc["entities"][1]["name"]
    msgs = messages_of(model_schema.validate(doc))
    assert "missing required key name" in msgs, msgs


def test_foreign_key_on_delete_outside_enumeration():
    doc = base_document()
    doc["entities"][1]["foreign_keys"] = [
        {
            "columns": ["customer_id"],
            "references": "ref('customer')",
            "on_delete": "explode",
        }
    ]
    msgs = messages_of(model_schema.validate(doc))
    matching = [m for m in msgs if m.startswith("must be one of") and "cascade" in m]
    assert matching, msgs


def test_entity_invalid_name():
    doc = base_document()
    doc["entities"][1]["name"] = "9x"
    msgs = messages_of(model_schema.validate(doc))
    assert "invalid name 9x" in msgs, msgs


def test_column_invalid_reference():
    doc = base_document()
    doc["entities"][1]["columns"][1]["references"] = "ref(customer)"
    msgs = messages_of(model_schema.validate(doc))
    assert "invalid reference ref(customer)" in msgs, msgs


def test_column_source_reference_with_double_quotes_is_valid():
    doc = copy.deepcopy(base_document())
    doc["sources"] = [
        {
            "name": "erp",
            "schema": "raw",
            "tables": [
                {
                    "name": "regions",
                    "columns": [{"name": "id", "type": "integer"}],
                }
            ],
        }
    ]
    doc["entities"][1]["columns"].append(
        {"name": "region_id", "type": "integer", "references": 'source("erp", "regions")'}
    )
    issues = model_schema.validate(doc)
    assert issues == [], messages_of(issues)