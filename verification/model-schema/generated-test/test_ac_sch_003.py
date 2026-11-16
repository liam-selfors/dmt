import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _issue_pairs(issues):
    return {(field(i, "pointer"), field(i, "message")) for i in issues}


def test_ac_sch_003_column_type_domain_and_empty_columns():
    data = {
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
        ]
    }

    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    pairs = _issue_pairs(issues)

    msg_td = "exactly one of type or domain is required"
    msg_empty = "columns must not be empty"

    assert ("/entities/0/columns/0", msg_td) in pairs, pairs
    assert ("/entities/0/columns/1", msg_td) in pairs, pairs
    assert ("/entities/1/columns", msg_empty) in pairs, pairs