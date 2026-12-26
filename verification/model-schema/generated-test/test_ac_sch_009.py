# hotdocs-criterion: sha256:fdabb1cb185cb0eb4dad45d15bd0031008f56f410be0da1cafb23eddf354ad8c
"""AC-SCH-009: rule-naming messages for empty column lists, unknown keys and a
missing required key, each pointing at or under the changed item (R-SCH-004)."""

import copy

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "domains": [
            {"name": "amount", "type": "integer"},
        ],
        "templates": [
            {"name": "audit", "columns": [{"name": "created_by", "type": "integer"}]},
        ],
        "sources": [
            {
                "name": "raw",
                "schema": "raw",
                "tables": [
                    {"name": "people", "columns": [{"name": "id", "type": "integer"}]},
                ],
            },
        ],
        "entities": [
            {
                "name": "parent",
                "columns": [{"name": "id", "type": "integer"}],
                "primary_key": ["id"],
            },
            {
                "name": "child",
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "parent_id", "type": "integer"},
                    {"name": "code", "type": "integer"},
                ],
                "primary_key": ["id"],
                "unique_keys": [{"columns": ["code"]}],
                "foreign_keys": [
                    {"columns": ["parent_id"], "references": "ref('parent')"},
                ],
                "checks": [{"expression": "id > 0"}],
                "indexes": [{"columns": ["parent_id"]}],
                "grants": [{"privilege": "select", "to": ["reporting"]}],
            },
        ],
    }


def _get(doc, pointer):
    node = doc
    for part in pointer.strip("/").split("/"):
        node = node[int(part)] if isinstance(node, list) else node[part]
    return node


def _set_empty_columns(doc, pointer):
    _get(doc, pointer)["columns"] = []


def _add_colour(doc, pointer):
    _get(doc, pointer)["colour"] = "red"


def _drop_columns(doc, pointer):
    del _get(doc, pointer)["columns"]


def _under(pointer, item):
    return pointer == item or pointer.startswith(item + "/")


CASES = [
    ("unique_key_empty_columns", "/entities/1/unique_keys/0", _set_empty_columns, None),
    ("template_empty_columns", "/templates/0", _set_empty_columns, None),
    ("colour_unique_key", "/entities/1/unique_keys/0", _add_colour, "unknown key colour"),
    ("colour_foreign_key", "/entities/1/foreign_keys/0", _add_colour, "unknown key colour"),
    ("colour_check", "/entities/1/checks/0", _add_colour, "unknown key colour"),
    ("colour_index", "/entities/1/indexes/0", _add_colour, "unknown key colour"),
    ("colour_grant", "/entities/1/grants/0", _add_colour, "unknown key colour"),
    ("colour_domain", "/domains/0", _add_colour, "unknown key colour"),
    ("colour_template", "/templates/0", _add_colour, "unknown key colour"),
    ("colour_source", "/sources/0", _add_colour, "unknown key colour"),
    ("colour_source_table", "/sources/0/tables/0", _add_colour, "unknown key colour"),
    ("foreign_key_without_columns", "/entities/1/foreign_keys/0", _drop_columns,
     "missing required key columns"),
]


def test_base_document_is_valid():
    assert list(model_schema.validate(base_document())) == []


@pytest.mark.parametrize(
    "item, mutate, expected_message",
    [(c[1], c[2], c[3]) for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_changed_item_gives_issue_at_or_under_it(item, mutate, expected_message):
    doc = copy.deepcopy(base_document())
    mutate(doc, item)

    issues = list(model_schema.validate(doc))
    assert len(issues) >= 1, "expected at least one issue for change at " + item

    pairs = [(field(i, "pointer"), field(i, "message")) for i in issues]
    for pointer, message in pairs:
        assert _under(pointer, item), (
            "issue pointer " + repr(pointer) + " (" + repr(message)
            + ") is not at or under " + repr(item)
        )

    if expected_message is not None:
        assert any(
            message == expected_message and _under(pointer, item)
            for pointer, message in pairs
        ), "expected " + repr(expected_message) + " at or under " + repr(item) + ", got " + repr(pairs)