# hotdocs-criterion: sha256:7caef339b6d56fed63d75f8f73bc00af3d0edca5d6a1b0bdca72bb056dabac90
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return {(field(i, "pointer"), field(i, "message")) for i in issues}


def test_ac_sch_003_type_domain_exclusivity_and_empty_columns():
    data = {
        "version": 1,
        "domains": [{"name": "d", "type": "int"}],
        "entities": [
            {
                "name": "e_one",
                "columns": [
                    {"name": "a"},
                    {"name": "b", "type": "int", "domain": "d"},
                ],
            },
            {
                "name": "e_two",
                "columns": [],
            },
        ],
    }

    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    pairs = _pairs(issues)

    msg_td = "exactly one of type or domain is required"
    msg_empty = "columns must not be empty"

    assert ("/entities/0/columns/0", msg_td) in pairs, pairs
    assert ("/entities/0/columns/1", msg_td) in pairs, pairs
    assert ("/entities/1/columns", msg_empty) in pairs, pairs


def test_ac_sch_003_valid_columns_not_reported():
    data = {
        "version": 1,
        "domains": [{"name": "d", "type": "int"}],
        "entities": [
            {
                "name": "e_ok",
                "columns": [
                    {"name": "a", "type": "int"},
                    {"name": "b", "domain": "d"},
                ],
            }
        ],
    }
    issues = model_schema.validate(data)
    messages = [field(i, "message") for i in issues]
    assert "exactly one of type or domain is required" not in messages
    assert "columns must not be empty" not in messages