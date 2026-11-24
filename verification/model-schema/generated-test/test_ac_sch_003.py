# hotdocs-criterion: sha256:b3cab6c004c597a4dec6b892cbcb449495618279a91fdf926ca8bbdfc3826a0d
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return {(field(i, "pointer"), field(i, "message")) for i in issues}


def test_ac_sch_003_type_domain_exclusivity_and_empty_columns():
    data = {
        "version": 1,
        "domains": [
            {"name": "d", "type": "int"},
        ],
        "entities": [
            {
                "name": "first_entity",
                "columns": [
                    {"name": "a"},
                    {"name": "b", "type": "int", "domain": "d"},
                ],
            },
            {
                "name": "second_entity",
                "columns": [],
            },
        ],
    }

    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    pairs = _pairs(issues)

    msg_type = "exactly one of type or domain is required"
    msg_empty = "columns must not be empty"

    assert ("/entities/0/columns/0", msg_type) in pairs, pairs
    assert ("/entities/0/columns/1", msg_type) in pairs, pairs
    assert ("/entities/1/columns", msg_empty) in pairs, pairs