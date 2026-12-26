# hotdocs-criterion: sha256:e0595b759432c5d60a6be8f7853fa6335f30fa0c955f4d47369602783da570f2
"""AC-SCH-012 (covers R-SCH-009): a unique key item of an entity or of a
source table may carry `enforcement` beside `name` and `columns`."""

import copy

import model_schema


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TARGET_POINTER = "/entities/0/unique_keys/0/enforcement"


def _model(entity_enforcement="test"):
    return {
        "version": 1,
        "entities": [
            {
                "name": "users",
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    {"name": "email", "type": "integer"},
                ],
                "unique_keys": [
                    {"columns": ["email"], "enforcement": entity_enforcement},
                ],
            }
        ],
        "sources": [
            {
                "name": "src",
                "schema": "raw",
                "tables": [
                    {
                        "name": "s",
                        "columns": [{"name": "code", "type": "integer"}],
                        "unique_keys": [
                            {
                                "name": "uq_s",
                                "columns": ["code"],
                                "enforcement": "informational",
                            }
                        ],
                    }
                ],
            }
        ],
    }


def _jsonschema_errors(schema, data):
    try:
        import jsonschema  # noqa: F401
    except Exception:
        return None
    import jsonschema as js

    cls = js.validators.validator_for(schema)
    validator = cls(schema)
    return list(validator.iter_errors(data))


def _error_pointers(errors):
    pointers = set()
    stack = list(errors)
    while stack:
        err = stack.pop()
        parts = list(err.absolute_path)
        pointers.add(
            "/" + "/".join(
                str(p).replace("~", "~0").replace("/", "~1") for p in parts
            )
            if parts
            else ""
        )
        stack.extend(getattr(err, "context", None) or [])
    return pointers


def test_json_schema_returns_dict():
    schema = model_schema.json_schema()
    assert isinstance(schema, dict)


def test_enforcement_on_unique_keys_is_valid():
    data = _model("test")
    issues = model_schema.validate(copy.deepcopy(data))
    assert list(issues) == [], [
        (field(i, "pointer"), field(i, "message")) for i in issues
    ]

    errors = _jsonschema_errors(model_schema.json_schema(), copy.deepcopy(data))
    if errors is not None:
        assert errors == [], [e.message for e in errors]


def test_invalid_enforcement_on_entity_unique_key_is_an_issue():
    data = _model("sometimes")
    issues = list(model_schema.validate(copy.deepcopy(data)))
    assert issues, "expected an issue for enforcement: sometimes"
    pointers = [field(i, "pointer") for i in issues]
    assert TARGET_POINTER in pointers, pointers

    errors = _jsonschema_errors(model_schema.json_schema(), copy.deepcopy(data))
    if errors is not None:
        assert errors, "json_schema() accepted enforcement: sometimes"
        assert TARGET_POINTER in _error_pointers(errors), _error_pointers(errors)