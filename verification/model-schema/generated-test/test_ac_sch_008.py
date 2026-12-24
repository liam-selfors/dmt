# hotdocs-criterion: sha256:74bbf0936491d82c505aaabeae5088c1baa7d23316a192b54bfdc569face5543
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
                    "name": "ping",
                    "method": "get",
                    "path": "/ping",
                    "handler": "app.handlers:ping",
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


def _set_resource_key(doc):
    doc["api"]["resources"][0]["key"] = []


def _set_resource_columns(doc):
    doc["api"]["resources"][0]["columns"] = []


def _set_create_columns(doc):
    doc["api"]["resources"][0]["operations"]["create"]["columns"] = []


def _set_update_columns(doc):
    doc["api"]["resources"][0]["operations"]["update"]["columns"] = []


def _set_shape_empty(doc):
    doc["api"]["shapes"]["S"] = {}


def _set_accepted_values_empty(doc):
    doc["api"]["shapes"]["S"]["f"] = {"type": "integer", "accepted_values": []}


@pytest.mark.parametrize(
    "mutate, pointer",
    [
        (_set_resource_key, "/api/resources/0/key"),
        (_set_resource_columns, "/api/resources/0/columns"),
        (_set_create_columns, "/api/resources/0/operations/create/columns"),
        (_set_update_columns, "/api/resources/0/operations/update/columns"),
        (_set_shape_empty, "/api/shapes/S"),
        (_set_accepted_values_empty, "/api/shapes/S/f/accepted_values"),
    ],
)
def test_empty_value_gives_must_not_be_empty(mutate, pointer):
    doc = copy.deepcopy(base_document())
    mutate(doc)
    assert issues_of(doc) == [(pointer, "must not be empty")]


def _list_filters_sort_empty(doc):
    doc["api"]["resources"][0]["operations"]["list"] = {"filters": [], "sort": []}


def _query_empty(doc):
    doc["api"]["routes"][0]["query"] = {}


def _resources_empty(doc):
    doc["api"]["resources"] = []


def _routes_empty(doc):
    doc["api"]["routes"] = []


def _shapes_empty(doc):
    doc["api"]["shapes"] = {}


@pytest.mark.parametrize(
    "mutate",
    [
        _list_filters_sort_empty,
        _query_empty,
        _resources_empty,
        _routes_empty,
        _shapes_empty,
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
    assert issues_of(doc) == [
        (
            "/api/resources/0/operations/" + operation,
            "missing required key columns",
        )
    ]


def test_not_found_invalid_code_gives_one_issue():
    doc = copy.deepcopy(base_document())
    doc["api"]["not_found"] = {"a": "b", "c": "D"}
    issues = issues_of(doc)
    assert len(issues) == 1
    assert issues[0][0] == "/api/not_found/c"


def test_current_user_without_entity():
    doc = copy.deepcopy(base_document())
    doc["api"]["current_user"] = {}
    assert issues_of(doc) == [("/api/current_user", "missing required key entity")]