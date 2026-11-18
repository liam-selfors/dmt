# hotdocs-criterion: sha256:cbc3e9f694795cbb14697a002c4e837b63038d2ff8d7878595f983d619d71169
import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _pairs(issues):
    return sorted((field(i, "pointer"), field(i, "message")) for i in issues)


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
    assert len(issues) == 2
    assert _pairs(issues) == sorted(
        [
            ("/entities/0/colour", "unknown key colour"),
            ("/entities/0/columns/0/nullable", "must be a boolean"),
        ]
    )


def test_ac_sch_002_none_is_empty_file():
    issues = model_schema.validate(None)
    assert isinstance(issues, list)
    assert len(issues) == 1
    assert field(issues[0], "pointer") == ""
    assert field(issues[0], "message") == "file is empty"