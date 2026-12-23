# hotdocs-criterion: sha256:8fd799058709a0cf92f5cf11ea37db9ab0dac76544da4309bb06f63a5156938c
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
                "name": "raw_src",
                "schema": "raw",
                "tables": [
                    {
                        "name": "src_table",
                        "columns": [{"name": "id", "type": "integer"}],
                    }
                ],
            }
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
                ],
                "primary_key": ["id"],
                "unique_keys": [{"name": "uq_child_parent_id", "columns": ["parent_id"]}],
                "foreign_keys": [
                    {"columns": ["parent_id"], "references": "ref('parent')"}
                ],
                "checks": [{"expression": "id > 0"}],
                "indexes": [{"columns": ["parent_id"]}],
                "grants": [{"privilege": "select", "to": ["reader"]}],
            },
        ],
    }


def get_at(doc, path):
    node = doc
    for part in path:
        node = node[part]
    return node


def pointer_of(path):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in path)


def at_or_under(pointer, prefix):
    return pointer == prefix or pointer.startswith(prefix + "/")


UNIQUE_KEY = ("entities", 1, "unique_keys", 0)
FOREIGN_KEY = ("entities", 1, "foreign_keys", 0)
CHECK = ("entities", 1, "checks", 0)
INDEX = ("entities", 1, "indexes", 0)
GRANT = ("entities", 1, "grants", 0)
DOMAIN = ("domains", 0)
TEMPLATE = ("templates", 0)
SOURCE = ("sources", 0)
SOURCE_TABLE = ("sources", 0, "tables", 0)


def test_base_document_is_valid():
    assert list(model_schema.validate(base_document())) == []


def _set_empty_columns(doc, path):
    get_at(doc, path)["columns"] = []


def _add_colour(doc, path):
    get_at(doc, path)["colour"] = "red"


def _drop_columns(doc, path):
    del get_at(doc, path)["columns"]


CASES = [
    ("unique_key_empty_columns", UNIQUE_KEY, _set_empty_columns, None),
    ("template_empty_columns", TEMPLATE, _set_empty_columns, None),
    ("unique_key_colour", UNIQUE_KEY, _add_colour, "unknown key colour"),
    ("foreign_key_colour", FOREIGN_KEY, _add_colour, "unknown key colour"),
    ("check_colour", CHECK, _add_colour, "unknown key colour"),
    ("index_colour", INDEX, _add_colour, "unknown key colour"),
    ("grant_colour", GRANT, _add_colour, "unknown key colour"),
    ("domain_colour", DOMAIN, _add_colour, "unknown key colour"),
    ("template_colour", TEMPLATE, _add_colour, "unknown key colour"),
    ("source_colour", SOURCE, _add_colour, "unknown key colour"),
    ("source_table_colour", SOURCE_TABLE, _add_colour, "unknown key colour"),
    ("foreign_key_without_columns", FOREIGN_KEY, _drop_columns, "missing required key columns"),
]


@pytest.mark.parametrize(
    "path,mutate,expected_message",
    [(c[1], c[2], c[3]) for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_ac_sch_009(path, mutate, expected_message):
    doc = base_document()
    mutated = copy.deepcopy(doc)
    mutate(mutated, path)

    issues = list(model_schema.validate(mutated))
    assert len(issues) >= 1, "expected at least one issue"

    prefix = pointer_of(path)
    pointers = [field(i, "pointer") for i in issues]
    messages = [field(i, "message") for i in issues]

    for p in pointers:
        assert at_or_under(p, prefix), (
            "issue pointer " + repr(p) + " is not at or under " + repr(prefix)
            + "; issues: " + repr(list(zip(pointers, messages)))
        )

    if expected_message is not None:
        matching = [
            (p, m) for p, m in zip(pointers, messages)
            if m == expected_message and at_or_under(p, prefix)
        ]
        assert matching, (
            "expected message " + repr(expected_message) + " under " + repr(prefix)
            + "; got: " + repr(list(zip(pointers, messages)))
        )