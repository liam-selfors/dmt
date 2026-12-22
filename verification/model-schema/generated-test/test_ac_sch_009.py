# hotdocs-criterion: sha256:556ebff3d989fcaf12740be0f117337d2ba4bb8e3b6a1b84d33e1e44e8899c8e
"""AC-SCH-009: empty column lists, unknown keys on nested items and a
foreign key without columns each give an issue at or under the changed item,
with plainly named messages (R-SCH-004)."""

import copy

import pytest

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_document():
    return {
        "version": 1,
        "domains": [
            {"name": "d_amount", "type": "integer"},
        ],
        "templates": [
            {"name": "t_audit", "columns": [{"name": "created_by", "type": "integer"}]},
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
                "name": "customer",
                "columns": [{"name": "id", "type": "integer"}],
                "primary_key": ["id"],
            },
            {
                "name": "orders",
                "templates": ["t_audit"],
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "customer_id", "type": "integer"},
                    {"name": "amount", "domain": "d_amount"},
                ],
                "primary_key": ["id"],
                "unique_keys": [{"name": "uq_orders_cid", "columns": ["customer_id"]}],
                "foreign_keys": [
                    {"columns": ["customer_id"], "references": "ref('customer')"},
                ],
                "checks": [{"expression": "amount >= 0"}],
                "indexes": [{"columns": ["customer_id"]}],
                "grants": [{"privilege": "select", "to": ["analyst"]}],
            },
        ],
    }


def get_at(doc, path):
    node = doc
    for part in path:
        node = node[part]
    return node


def pointer_of(path):
    return "".join("/" + str(p) for p in path)


def at_or_under(pointer, item_pointer):
    return pointer == item_pointer or pointer.startswith(item_pointer + "/")


def issues_of(doc):
    issues = model_schema.validate(doc)
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


def test_base_document_is_valid():
    assert issues_of(base_document()) == []


def set_empty_columns(doc, path):
    get_at(doc, path)["columns"] = []


def add_colour(doc, path):
    get_at(doc, path)["colour"] = "red"


def drop_columns(doc, path):
    del get_at(doc, path)["columns"]


EMPTY_COLUMNS_CASES = [
    ("unique_key_empty_columns", ["entities", 1, "unique_keys", 0]),
    ("template_empty_columns", ["templates", 0]),
]

UNKNOWN_KEY_CASES = [
    ("unique_key", ["entities", 1, "unique_keys", 0]),
    ("foreign_key", ["entities", 1, "foreign_keys", 0]),
    ("check", ["entities", 1, "checks", 0]),
    ("index", ["entities", 1, "indexes", 0]),
    ("grant", ["entities", 1, "grants", 0]),
    ("domain", ["domains", 0]),
    ("template", ["templates", 0]),
    ("source", ["sources", 0]),
    ("source_table", ["sources", 0, "tables", 0]),
]


@pytest.mark.parametrize(
    "path", [c[1] for c in EMPTY_COLUMNS_CASES], ids=[c[0] for c in EMPTY_COLUMNS_CASES]
)
def test_empty_columns_gives_issue_at_or_under_item(path):
    doc = base_document()
    set_empty_columns(doc, path)
    issues = issues_of(doc)
    item = pointer_of(path)
    assert issues, "expected at least one issue for " + item
    assert any(at_or_under(p, item) for p, _ in issues), issues


@pytest.mark.parametrize(
    "path", [c[1] for c in UNKNOWN_KEY_CASES], ids=[c[0] for c in UNKNOWN_KEY_CASES]
)
def test_unknown_key_colour(path):
    doc = base_document()
    add_colour(doc, path)
    issues = issues_of(doc)
    item = pointer_of(path)
    assert issues, "expected at least one issue for " + item
    matching = [
        (p, m) for p, m in issues if m == "unknown key colour" and at_or_under(p, item)
    ]
    assert matching, issues


def test_foreign_key_without_columns():
    path = ["entities", 1, "foreign_keys", 0]
    doc = base_document()
    drop_columns(doc, path)
    issues = issues_of(doc)
    item = pointer_of(path)
    assert issues
    matching = [
        (p, m)
        for p, m in issues
        if m == "missing required key columns" and at_or_under(p, item)
    ]
    assert matching, issues


def test_base_document_not_mutated_between_cases():
    doc = base_document()
    snapshot = copy.deepcopy(doc)
    model_schema.validate(doc)
    assert doc == snapshot