# hotdocs-criterion: sha256:ddaeec9d62b1f41ed577635fa248638f0d470ae2656ce3d059ed3f97ef998266
import copy

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "product",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    {"name": "slug", "type": "integer"},
                ],
            }
        ],
        "api": {
            "resources": [
                {
                    "entity": "ref('product')",
                    "path": "/products",
                    "operations": {
                        "list": {},
                        "get": {},
                        "create": {"columns": ["slug"]},
                        "update": {"columns": ["slug"]},
                    },
                }
            ],
            "routes": [
                {
                    "name": "lookup",
                    "method": "get",
                    "path": "/lookup",
                    "handler": "app.handlers:lookup",
                    "query": {"q": "integer"},
                }
            ],
            "shapes": {"S": {"f": "integer"}},
        },
    }


def issues_of(data):
    result = model_schema.validate(data)
    return [(field(i, "pointer"), field(i, "message")) for i in result]


def test_base_document_is_valid():
    assert issues_of(base_document()) == []


def _set_key(doc):
    doc["api"]["resources"][0]["key"] = []


def _set_columns(doc):
    doc["api"]["resources"][0]["columns"] = []


def _set_create_columns(doc):
    doc["api"]["resources"][0]["operations"]["create"]["columns"] = []


def _set_update_columns(doc):
    doc["api"]["resources"][0]["operations"]["update"]["columns"] = []


def _set_shape(doc):
    doc["api"]["shapes"]["S"] = {}


def _set_accepted_values(doc):
    doc["api"]["shapes"]["S"]["f"] = {"type": "integer", "accepted_values": []}


@pytest.mark.parametrize(
    "mutate, pointer",
    [
        (_set_key, "/api/resources/0/key"),
        (_set_columns, "/api/resources/0/columns"),
        (_set_create_columns, "/api/resources/0/operations/create/columns"),
        (_set_update_columns, "/api/resources/0/operations/update/columns"),
        (_set_shape, "/api/shapes/S"),
        (_set_accepted_values, "/api/shapes/S/f/accepted_values"),
    ],
)
def test_empty_value_gives_must_not_be_empty(mutate, pointer):
    doc = copy.deepcopy(base_document())
    mutate(doc)
    assert issues_of(doc) == [(pointer, "must not be empty")]


def _empty_filters(doc):
    doc["api"]["resources"][0]["operations"]["list"]["filters"] = []


def _empty_sort(doc):
    doc["api"]["resources"][0]["operations"]["list"]["sort"] = []


def _empty_query(doc):
    doc["api"]["routes"][0]["query"] = {}


def _empty_resources(doc):
    doc["api"]["resources"] = []


def _empty_routes(doc):
    doc["api"]["routes"] = []


def _empty_shapes(doc):
    doc["api"]["shapes"] = {}


@pytest.mark.parametrize(
    "mutate",
    [
        _empty_filters,
        _empty_sort,
        _empty_query,
        _empty_resources,
        _empty_routes,
        _empty_shapes,
    ],
)
def test_allowed_empty_values_give_no_issue(mutate):
    doc = copy.deepcopy(base_document())
    mutate(doc)
    assert issues_of(doc) == []


@pytest.mark.parametrize("operation", ["create", "update"])
def test_operation_without_columns_is_missing_required_key(operation):
    doc = copy.deepcopy(base_document())
    del doc["api"]["resources"][0]["operations"][operation]["columns"]
    issues = issues_of(doc)
    assert (
        "/api/resources/0/operations/" + operation,
        "missing required key columns",
    ) in issues


def test_not_found_invalid_code_gives_one_issue_at_that_value():
    doc = copy.deepcopy(base_document())
    doc["api"]["not_found"] = {"a": "b", "c": "D"}
    issues = issues_of(doc)
    assert len(issues) == 1
    assert issues[0][0] == "/api/not_found/c"


def test_current_user_without_entity_is_missing_required_key():
    doc = copy.deepcopy(base_document())
    doc["api"]["current_user"] = {}
    issues = issues_of(doc)
    assert ("/api/current_user", "missing required key entity") in issues