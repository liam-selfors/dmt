# hotdocs-criterion: sha256:1c3bcd05230f2e8acb75198df57c966d054e531f9732e1ec1476273af8516f83
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_pairs(issues):
    return [(field(i, "pointer"), field(i, "message")) for i in issues]


def test_ac_sch_002_reports_every_violation():
    data = {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [{"name": "id", "type": "bigint", "nullable": "yes"}],
                "colour": 1,
            }
        ],
    }
    issues = model_schema.validate(data)
    assert isinstance(issues, list)
    pairs = as_pairs(issues)
    assert len(pairs) == 2, pairs
    assert sorted(pairs) == sorted(
        [
            ("/entities/0/colour", "unknown key colour"),
            ("/entities/0/columns/0/nullable", "must be a boolean"),
        ]
    ), pairs


def test_ac_sch_002_none_is_empty_file():
    issues = model_schema.validate(None)
    assert isinstance(issues, list)
    pairs = as_pairs(issues)
    assert pairs == [("", "file is empty")], pairs