# hotdocs-criterion: sha256:33fd19125b005d3918b6b669c1f5c4c0d38550d557e55cc66276f5c096e6bbfc
"""AC-SCH-004: validate names the violated rule plainly in each message."""

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def messages(data):
    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    return [field(issue, "message") for issue in issues]


def entity_doc(entity):
    return {"version": 1, "entities": [entity]}


def test_version_other_than_1_reports_version_must_be_1():
    data = {
        "version": 2,
        "entities": [
            {"name": "customer", "columns": [{"name": "id", "type": "integer"}]}
        ],
    }
    assert "version must be 1" in messages(data)


def test_entity_missing_name_reports_missing_required_key_name():
    data = entity_doc({"columns": [{"name": "id", "type": "integer"}]})
    assert "missing required key name" in messages(data)


def test_foreign_key_on_delete_outside_enumeration_reports_must_be_one_of():
    data = entity_doc(
        {
            "name": "orders",
            "columns": [
                {"name": "id", "type": "integer"},
                {"name": "customer_id", "type": "integer"},
            ],
            "foreign_keys": [
                {
                    "columns": ["customer_id"],
                    "references": "ref('customer')",
                    "on_delete": "explode",
                }
            ],
        }
    )
    found = messages(data)
    matching = [
        m for m in found if m.startswith("must be one of") and "cascade" in m
    ]
    assert matching, found


def test_entity_named_9x_reports_invalid_name():
    data = entity_doc(
        {"name": "9x", "columns": [{"name": "id", "type": "integer"}]}
    )
    assert "invalid name 9x" in messages(data)


def test_column_references_unquoted_ref_reports_invalid_reference():
    data = entity_doc(
        {
            "name": "orders",
            "columns": [
                {"name": "id", "type": "integer"},
                {
                    "name": "customer_id",
                    "type": "integer",
                    "references": "ref(customer)",
                },
            ],
        }
    )
    assert "invalid reference ref(customer)" in messages(data)


def test_column_references_double_quoted_source_reports_no_issues():
    data = entity_doc(
        {
            "name": "orders",
            "columns": [
                {"name": "id", "type": "integer"},
                {
                    "name": "region_id",
                    "type": "integer",
                    "references": 'source("erp", "regions")',
                },
            ],
        }
    )
    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    assert issues == [], [field(i, "message") for i in issues]