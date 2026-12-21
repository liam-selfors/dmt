# hotdocs-criterion: sha256:8642686ef109bcb1d47ad07d3678a7ce4e3759bafb28924562f4d2d81e3f315e
import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [
                    {
                        "name": "s",
                        "type": "string",
                        "accepted_values": ["a", 1, 2.5, True, None],
                    }
                ],
            }
        ],
        "domains": [
            {"name": "d", "type": "string", "accepted_values": ["a"]}
        ],
        "sources": [{"name": "erp", "schema": "raw-data 2024"}],
    }


def pointers(issues):
    return [field(issue, "pointer") for issue in issues]


def test_scalar_accepted_values_and_free_source_schema_are_valid():
    issues = model_schema.validate(base_document())
    assert isinstance(issues, list)
    assert issues == [], pointers(issues)


def test_list_item_in_column_accepted_values_is_reported():
    doc = base_document()
    doc["entities"][0]["columns"][0]["accepted_values"] = ["a", ["b"]]
    issues = model_schema.validate(doc)
    assert isinstance(issues, list)
    assert len(issues) >= 1
    assert "/entities/0/columns/0/accepted_values/1" in pointers(issues), pointers(issues)


def test_mapping_item_in_domain_accepted_values_is_reported():
    doc = base_document()
    doc["domains"][0]["accepted_values"] = ["a", {"b": 1}]
    issues = model_schema.validate(doc)
    assert isinstance(issues, list)
    assert len(issues) >= 1
    assert "/domains/0/accepted_values/1" in pointers(issues), pointers(issues)


def test_validate_does_not_depend_on_shared_state():
    doc = base_document()
    snapshot = copy.deepcopy(doc)
    assert model_schema.validate(doc) == []
    assert doc == snapshot