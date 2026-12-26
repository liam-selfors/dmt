# hotdocs-criterion: sha256:cdefa651f2158edbd1d4a3edf050989023a3eab617f898eede1c9e1171b542a7
"""AC-SCH-011: an index may carry a `postgres` mapping with only `method` and `opclass` (R-SCH-008, D18)."""

import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


BASE_INDEX = {"columns": ["label"]}


def make_model(index):
    return {
        "version": 1,
        "entities": [
            {
                "name": "item",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    {"name": "label", "type": "text"},
                ],
                "indexes": [copy.deepcopy(index)],
            }
        ],
    }


def issues_for(index):
    result = model_schema.validate(make_model(index))
    assert isinstance(result, list)
    return [(field(i, "pointer"), field(i, "message")) for i in result]


def with_index(**extra):
    index = dict(BASE_INDEX)
    index.update(extra)
    return index


def test_json_schema_returns_new_dict():
    a = model_schema.json_schema()
    b = model_schema.json_schema()
    assert isinstance(a, dict)
    assert isinstance(b, dict)
    assert a is not b


def test_baseline_index_has_no_issues():
    assert issues_for(BASE_INDEX) == []


def test_gin_trgm_ops_has_no_issues():
    index = with_index(postgres={"method": "gin", "opclass": ["gin_trgm_ops"]})
    assert issues_for(index) == []


def test_null_opclass_has_no_issues():
    index = with_index(postgres={"opclass": [None]})
    assert issues_for(index) == []


def test_empty_postgres_has_no_issues():
    index = with_index(postgres={})
    assert issues_for(index) == []


def test_unknown_key_under_postgres():
    index = with_index(postgres={"method": "gin", "ops": ["x"]})
    issues = issues_for(index)
    base = "/entities/0/indexes/0/postgres"
    matching = [
        (p, m)
        for p, m in issues
        if p in (base, base + "/ops") and "unknown key" in m and "ops" in m
    ]
    assert matching, issues


def test_method_directly_on_index():
    index = with_index(method="gin")
    issues = issues_for(index)
    base = "/entities/0/indexes/0"
    matching = [
        (p, m)
        for p, m in issues
        if p in (base, base + "/method") and "unknown key" in m and "method" in m
    ]
    assert matching, issues


def test_non_string_opclass_item():
    index = with_index(postgres={"opclass": [1]})
    issues = issues_for(index)
    pointers = [p for p, _ in issues]
    assert "/entities/0/indexes/0/postgres/opclass/0" in pointers, issues