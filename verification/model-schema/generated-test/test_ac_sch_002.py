# hotdocs-criterion: sha256:8ac99815feb7e6e6be85718607435a539a3e923d1b9d701262bd55f74a523ba0
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return sorted((field(i, "pointer"), field(i, "message")) for i in issues)


def test_ac_sch_002_reports_every_violation_and_empty_file():
    document = {
        "version": 1,
        "entities": [
            {
                "name": "c",
                "columns": [{"name": "id", "type": "bigint", "nullable": "yes"}],
                "colour": 1,
            }
        ],
    }

    first = model_schema.validate(document)
    second = model_schema.validate(None)

    first = list(first)
    assert len(first) == 2, _pairs(first)
    assert _pairs(first) == sorted(
        [
            ("/entities/0/colour", "unknown key colour"),
            ("/entities/0/columns/0/nullable", "must be a boolean"),
        ]
    )

    second = list(second)
    assert len(second) == 1, _pairs(second)
    assert field(second[0], "pointer") == ""
    assert field(second[0], "message") == "file is empty"