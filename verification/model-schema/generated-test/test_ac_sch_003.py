# hotdocs-criterion: sha256:35cce2c00d9e220cf3e319dcd6dc67ebe5c42748be9730e4b1038c525d2615d1
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


def test_ac_sch_003_type_domain_exclusivity_and_empty_columns():
    data = {
        "version": 1,
        "domains": [{"name": "d", "type": "int"}],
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

    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    pairs = _pairs(issues)

    msg = "exactly one of type or domain is required"
    assert ("/entities/0/columns/0", msg) in pairs, pairs
    assert ("/entities/0/columns/1", msg) in pairs, pairs
    assert ("/entities/1/columns", "columns must not be empty") in pairs, pairs