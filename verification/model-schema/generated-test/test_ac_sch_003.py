# hotdocs-criterion: sha256:2fc359c2eb64a650bea59ae0ee13d280cbd2beb453809b32f1bf1a045d916528
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TYPE_OR_DOMAIN = "exactly one of type or domain is required"
EMPTY_COLUMNS = "columns must not be empty"


def _document():
    return {
        "version": 1,
        "entities": [
            {
                "name": "first",
                "columns": [
                    {"name": "a"},
                    {"name": "b", "type": "int", "domain": "d"},
                ],
            },
            {
                "name": "second",
                "columns": [],
            },
        ],
    }


def _pairs(issues):
    return {(field(i, "pointer"), field(i, "message")) for i in issues}


def test_ac_sch_003_column_neither_type_nor_domain_reported():
    issues = model_schema.validate(_document())
    assert isinstance(issues, list)
    assert ("/entities/0/columns/0", TYPE_OR_DOMAIN) in _pairs(issues)


def test_ac_sch_003_column_both_type_and_domain_reported():
    issues = model_schema.validate(_document())
    assert ("/entities/0/columns/1", TYPE_OR_DOMAIN) in _pairs(issues)


def test_ac_sch_003_empty_columns_without_templates_reported():
    issues = model_schema.validate(_document())
    assert ("/entities/1/columns", EMPTY_COLUMNS) in _pairs(issues)


def test_ac_sch_003_all_issues_together():
    issues = model_schema.validate(_document())
    pairs = _pairs(issues)
    expected = {
        ("/entities/0/columns/0", TYPE_OR_DOMAIN),
        ("/entities/0/columns/1", TYPE_OR_DOMAIN),
        ("/entities/1/columns", EMPTY_COLUMNS),
    }
    assert expected <= pairs


def test_ac_sch_003_issues_not_reported_at_wrong_pointers():
    issues = model_schema.validate(_document())
    pairs = _pairs(issues)
    # The first entity has non-empty columns: no empty-columns issue there.
    assert ("/entities/0/columns", EMPTY_COLUMNS) not in pairs