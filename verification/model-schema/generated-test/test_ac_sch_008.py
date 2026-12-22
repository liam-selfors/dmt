# hotdocs-criterion: sha256:3fa3ba06f51ae7347989fd8baabfeb15df992b598d2fbe8acc5ef640fc7807f8
"""AC-SCH-008: empty values in the api section, and missing required keys."""

import copy

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def issues_of(data):
    result = model_schema.validate(data)
    return [(field(i, "pointer"), field(i, "message")) for i in result]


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
                    "name": "search",
                    "method": "get",
                    "path": "/search",
                    "handler": "app.handlers:search",
                    "query": {"q": "integer"},
                }
            ],
            "shapes": {"S": {"f": "integer"}},
        },
    }


def test_base_document_is_valid():
    assert issues_of(base_document()) == []


def _set_key(d):
    d["api"]["resources"][0]["key"] = []


def _set_columns(d):
    d["api"]["resources"][0]["columns"] = []


def _set_create_columns(d):
    d["api"]["resources"][0]["operations"]["create"]["columns"] = []


def _set_update_columns(d):
    d["api"]["resources"][0]["operations"]["update"]["columns"] = []


def _set_shape(d):
    d["api"]["shapes"]["S"] = {}


def _set_accepted_values(d):
    d["api"]["shapes"]["S"]["f"] = {"type": "integer", "accepted_values": []}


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
    data = copy.deepcopy(base_document())
    mutate(data)
    assert issues_of(data) == [(pointer, "must not be empty")]


def _list_filters_sort(d):
    d["api"]["resources"][0]["operations"]["list"] = {"filters": [], "sort": []}


def _empty_query(d):
    d["api"]["routes"][0]["query"] = {}


def _empty_resources(d):
    d["api"]["resources"] = []


def _empty_routes(d):
    d["api"]["routes"] = []


def _empty_shapes(d):
    d["api"]["shapes"] = {}


@pytest.mark.parametrize(
    "mutate",
    [_list_filters_sort, _empty_query, _empty_resources, _empty_routes, _empty_shapes],
)
def test_allowed_empty_values_give_no_issue(mutate):
    data = copy.deepcopy(base_document())
    mutate(data)
    assert issues_of(data) == []


@pytest.mark.parametrize("operation", ["create", "update"])
def test_operation_without_columns_is_missing_required_key(operation):
    data = copy.deepcopy(base_document())
    del data["api"]["resources"][0]["operations"][operation]["columns"]
    assert issues_of(data) == [
        ("/api/resources/0/operations/" + operation, "missing required key columns")
    ]


def test_not_found_bad_code_gives_one_issue_at_that_entry():
    data = copy.deepcopy(base_document())
    data["api"]["not_found"] = {"a": "b", "c": "D"}
    issues = issues_of(data)
    assert len(issues) == 1
    assert issues[0][0] == "/api/not_found/c"


def test_current_user_without_entity_is_missing_required_key():
    data = copy.deepcopy(base_document())
    data["api"]["current_user"] = {}
    assert issues_of(data) == [("/api/current_user", "missing required key entity")]