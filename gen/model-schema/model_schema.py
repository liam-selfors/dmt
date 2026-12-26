"""Structural validation of version-1 dmt model files.

`json_schema()` publishes the version-1 model file format as a JSON Schema
(Draft 2020-12); `validate(data)` checks one parsed model file against it and
reports every violation as a `SchemaIssue` carrying the JSON Pointer of the
offending value and a plainly worded message.
"""

from dataclasses import dataclass

from jsonschema import Draft202012Validator

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"

NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*$"
NAME_MAX_LENGTH = 128
REF_PATTERN = (
    r"^\s*(ref\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*"
    r"(,\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*)?\)"
    r"|source\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*,"
    r"\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*\))\s*$"
)
PATH_PATTERN = (
    r"^(/([A-Za-z0-9._~-]+|\{[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*\}))+$"
)
IMPORT_PATTERN = (
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
)
CODE_PATTERN = r"^[a-z][a-z0-9_]*$"
SHAPE_PATTERN = r"^[A-Z][A-Za-z0-9]*$"
FIELD_PATTERN = r"^[A-Za-z][A-Za-z0-9_]*$"
COLUMN_REF_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$"
SORT_PATTERN = r"^-?[A-Za-z_][A-Za-z0-9_$]*$"

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
FK_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]
RESOURCE_ACCESS = ["public", "signed_in", "owner"]
ROUTE_ACCESS = ["public", "signed_in"]
HTTP_METHODS = ["get", "post", "put", "patch", "delete"]

_COLUMN_REF = "#/$defs/column"
_FIELD_REF = "#/$defs/field"


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


# ---------------------------------------------------------------------------
# Schema construction
# ---------------------------------------------------------------------------


def _string():
    return {"type": "string"}


def _boolean():
    return {"type": "boolean"}


def _pattern(pattern):
    return {"type": "string", "pattern": pattern}


def _name():
    return {"type": "string", "pattern": NAME_PATTERN, "maxLength": NAME_MAX_LENGTH}


def _ref():
    return _pattern(REF_PATTERN)


def _enum(values):
    return {"enum": list(values)}


def _list(items):
    return {"type": "array", "items": items}


def _non_empty_list(items):
    schema = _list(items)
    schema["minItems"] = 1
    return schema


def _one_item_list(items):
    schema = _non_empty_list(items)
    schema["maxItems"] = 1
    return schema


def _mapping(properties, required):
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(required),
    }


def _exactly_one(first, second):
    return [{"required": [first]}, {"required": [second]}]


def _scalar():
    return {"type": ["string", "number", "boolean", "null"]}


def _default():
    return {
        "anyOf": [
            {"type": ["null", "string", "number", "boolean"]},
            _mapping({"sql": _string()}, ["sql"]),
        ]
    }


def _primary_key():
    return {
        "anyOf": [
            _list(_name()),
            _mapping(
                {
                    "columns": _list(_name()),
                    "enforcement": _enum(ENFORCEMENTS),
                    "name": _name(),
                },
                ["columns"],
            ),
        ]
    }


def _column():
    schema = _mapping(
        {
            "name": _name(),
            "type": _string(),
            "domain": _name(),
            "nullable": _boolean(),
            "default": _default(),
            "identity": _boolean(),
            "primary_key": _boolean(),
            "unique": _boolean(),
            "references": _ref(),
            "description": _string(),
            "classification": _enum(CLASSIFICATIONS),
            "tags": _list(_string()),
            "accepted_values": _list(_scalar()),
            "meta": {"type": "object"},
            "renamed_from": _name(),
        },
        ["name"],
    )
    schema["oneOf"] = _exactly_one("type", "domain")
    return schema


def _columns():
    return _list({"$ref": _COLUMN_REF})


def _unique_key():
    return _mapping(
        {
            "name": _name(),
            "columns": _non_empty_list(_name()),
            "enforcement": _enum(ENFORCEMENTS),
        },
        ["columns"],
    )


def _foreign_key():
    return _mapping(
        {
            "name": _name(),
            "columns": _list(_name()),
            "references": _ref(),
            "referenced_columns": _list(_name()),
            "on_delete": _enum(FK_ACTIONS),
            "on_update": _enum(FK_ACTIONS),
            "cardinality": _enum(CARDINALITIES),
            "optional": _boolean(),
            "enforcement": _enum(ENFORCEMENTS),
        },
        ["columns", "references"],
    )


def _check():
    return _mapping(
        {
            "name": _name(),
            "expression": _string(),
            "enforcement": _enum(ENFORCEMENTS),
        },
        ["expression"],
    )


def _index():
    return _mapping(
        {
            "name": _name(),
            "columns": _list(_name()),
            "unique": _boolean(),
            "postgres": _mapping(
                {
                    "method": {"type": "string", "minLength": 1},
                    "opclass": _list({"type": ["string", "null"], "minLength": 1}),
                },
                [],
            ),
        },
        ["columns"],
    )


def _grant():
    return _mapping(
        {
            "privilege": _enum(PRIVILEGES),
            "to": _non_empty_list(_string()),
        },
        ["privilege", "to"],
    )


def _entity():
    return _mapping(
        {
            "name": _name(),
            "schema": _name(),
            "description": _string(),
            "subject_area": _string(),
            "tags": _list(_string()),
            "owner": _string(),
            "meta": {"type": "object"},
            "templates": _list(_name()),
            "columns": _columns(),
            "primary_key": _primary_key(),
            "unique_keys": _list(_unique_key()),
            "foreign_keys": _list(_foreign_key()),
            "checks": _list(_check()),
            "indexes": _list(_index()),
            "physical": {"type": "object", "additionalProperties": {"type": "object"}},
            "grants": _list(_grant()),
            "renamed_from": _name(),
            "enabled": _boolean(),
        },
        ["name", "columns"],
    )


def _domain():
    return _mapping(
        {
            "name": _name(),
            "type": _string(),
            "nullable": _boolean(),
            "description": _string(),
            "classification": _enum(CLASSIFICATIONS),
            "tags": _list(_string()),
            "accepted_values": _list(_scalar()),
            "checks": _list(_string()),
        },
        ["name", "type"],
    )


def _template():
    return _mapping(
        {
            "name": _name(),
            "columns": _non_empty_list({"$ref": _COLUMN_REF}),
        },
        ["name", "columns"],
    )


def _source_table():
    return _mapping(
        {
            "name": _name(),
            "description": _string(),
            "columns": _columns(),
            "primary_key": _primary_key(),
            "unique_keys": _list(_unique_key()),
        },
        ["name"],
    )


def _source():
    return _mapping(
        {
            "name": _name(),
            "database": _string(),
            "schema": _string(),
            "description": _string(),
            "tables": _list(_source_table()),
        },
        ["name", "schema"],
    )


def _field_type_forms():
    return [_string(), _one_item_list(_string())]


def _field():
    mapping = _mapping(
        {
            "type": {"anyOf": _field_type_forms()},
            "column": _pattern(COLUMN_REF_PATTERN),
            "nullable": _boolean(),
            "required": _boolean(),
            "accepted_values": _non_empty_list({"type": ["string", "number", "boolean"]}),
            "min": {"type": "number"},
            "max": {"type": "number"},
        },
        [],
    )
    mapping["oneOf"] = _exactly_one("type", "column")
    return {"anyOf": _field_type_forms() + [mapping]}


def _fields():
    return {
        "type": "object",
        "propertyNames": {"pattern": FIELD_PATTERN},
        "additionalProperties": {"$ref": _FIELD_REF},
    }


def _operation(extra, required):
    properties = {
        "access": _enum(RESOURCE_ACCESS),
        "guard": _pattern(IMPORT_PATTERN),
    }
    properties.update(extra)
    return _mapping(properties, required)


def _resource():
    return _mapping(
        {
            "entity": _ref(),
            "path": _pattern(PATH_PATTERN),
            "key": {"anyOf": [_name(), _non_empty_list(_name())]},
            "columns": _non_empty_list(_name()),
            "access": _enum(RESOURCE_ACCESS),
            "guard": _pattern(IMPORT_PATTERN),
            "owner": _name(),
            "operations": {
                "type": "object",
                "additionalProperties": False,
                "minProperties": 1,
                "properties": {
                    "list": _operation(
                        {
                            "filters": _list(_name()),
                            "sort": _list(_pattern(SORT_PATTERN)),
                            "page_size": {"type": "integer", "minimum": 1, "maximum": 200},
                        },
                        [],
                    ),
                    "get": _operation({}, []),
                    "create": _operation(
                        {
                            "columns": _non_empty_list(_name()),
                            "conflict": _pattern(CODE_PATTERN),
                        },
                        ["columns"],
                    ),
                    "update": _operation(
                        {"columns": _non_empty_list(_name())},
                        ["columns"],
                    ),
                    "delete": _operation({}, []),
                },
                "required": [],
            },
        },
        ["entity", "path", "operations"],
    )


def _route():
    return _mapping(
        {
            "name": _pattern(CODE_PATTERN),
            "method": _enum(HTTP_METHODS),
            "path": _pattern(PATH_PATTERN),
            "handler": _pattern(IMPORT_PATTERN),
            "access": _enum(ROUTE_ACCESS),
            "guard": _pattern(IMPORT_PATTERN),
            "lock": _ref(),
            "body": _pattern(SHAPE_PATTERN),
            "query": _fields(),
            "response": {
                "anyOf": [
                    _pattern(SHAPE_PATTERN),
                    _one_item_list(_pattern(SHAPE_PATTERN)),
                ]
            },
            "status": {"type": "integer", "minimum": 200, "maximum": 299},
            "refusals": {
                "type": "object",
                "propertyNames": {"pattern": CODE_PATTERN},
                "additionalProperties": {"type": "integer", "minimum": 400, "maximum": 499},
            },
        },
        ["name", "method", "path", "handler"],
    )


def _api():
    shape = _fields()
    shape["minProperties"] = 1
    return _mapping(
        {
            "title": _string(),
            "current_user": _mapping({"entity": _ref()}, ["entity"]),
            "not_found": {
                "type": "object",
                "propertyNames": {"pattern": NAME_PATTERN, "maxLength": NAME_MAX_LENGTH},
                "additionalProperties": _pattern(CODE_PATTERN),
            },
            "max_body_bytes": {"type": "integer", "minimum": 1},
            "resources": _list(_resource()),
            "routes": _list(_route()),
            "shapes": {
                "type": "object",
                "propertyNames": {"pattern": SHAPE_PATTERN},
                "additionalProperties": shape,
            },
        },
        [],
    )


def _build_schema():
    schema = {
        "$schema": SCHEMA_DIALECT,
        "$id": SCHEMA_ID,
        "title": "dmt model file (format version 1)",
    }
    schema.update(
        _mapping(
            {
                "version": {"const": 1},
                "entities": _list(_entity()),
                "domains": _list(_domain()),
                "templates": _list(_template()),
                "sources": _list(_source()),
                "api": _api(),
            },
            ["version"],
        )
    )
    schema["$defs"] = {"column": _column(), "field": _field()}
    return schema


def json_schema():
    """Return the version-1 model file JSON Schema (a new dict each call)."""
    return _build_schema()


_VALIDATOR = Draft202012Validator(_build_schema())


# ---------------------------------------------------------------------------
# Error translation
# ---------------------------------------------------------------------------

_TYPE_WORDS = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "array": "list",
    "object": "mapping",
}

_PATTERN_WORDS = {
    NAME_PATTERN: "invalid name",
    REF_PATTERN: "invalid reference",
    PATH_PATTERN: "invalid path",
    IMPORT_PATTERN: "invalid import path",
    CODE_PATTERN: "invalid code",
    SHAPE_PATTERN: "invalid name",
    FIELD_PATTERN: "invalid name",
    SORT_PATTERN: "invalid name",
    COLUMN_REF_PATTERN: "invalid column reference",
}


def _pointer(path):
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in path
    )


def _as_list(types):
    return [types] if isinstance(types, str) else list(types)


def _must_be(types):
    words = []
    for name in types:
        if name != "null" and _TYPE_WORDS[name] not in words:
            words.append(_TYPE_WORDS[name])
    phrases = ["a " + word for word in words]
    text = phrases[-1]
    if phrases[:-1]:
        text = ", ".join(phrases[:-1]) + " or " + text
    return "must be " + text


def _value_path(error, path):
    """Path of the offending value; a failing property name points at its value."""
    if list(error.absolute_schema_path)[-2] == "propertyNames":
        return path + [error.instance]
    return path


def _pattern_message(error, path):
    pattern = error.schema["pattern"]
    word = _PATTERN_WORDS[pattern]
    if pattern == CODE_PATTERN and path[-3] == "routes":
        word = "invalid name"
    return f"{word} {error.instance}"


def _on_additional_properties(error, path, found):
    properties = error.schema["properties"]
    for key in error.instance:
        if key not in properties:
            found.add((_pointer(path + [key]), f"unknown key {key}"))


def _on_required(error, path, found):
    for key in error.validator_value:
        if key not in error.instance:
            found.add((_pointer(path), f"missing required key {key}"))


def _on_type(error, path, found):
    found.add((_pointer(path), _must_be(_as_list(error.validator_value))))


def _on_enum(error, path, found):
    values = ", ".join(str(value) for value in error.validator_value)
    found.add((_pointer(path), f"must be one of {values}"))


def _on_const(error, path, found):
    found.add((_pointer(path), "version must be 1"))


def _on_name_rule(error, path, found):
    path = _value_path(error, path)
    found.add((_pointer(path), _pattern_message(error, path)))


def _on_not_empty(error, path, found):
    found.add((_pointer(path), "must not be empty"))


def _on_min_items(error, path, found):
    if error.schema.get("maxItems") == 1:
        found.add((_pointer(path), "must have exactly one item"))
    else:
        found.add((_pointer(path), "must not be empty"))


def _on_max_items(error, path, found):
    found.add((_pointer(path), "must have exactly one item"))


def _on_range(error, path, found):
    schema = error.schema
    if "maximum" in schema:
        message = f"must be between {schema['minimum']} and {schema['maximum']}"
    else:
        message = f"must be at least {schema['minimum']}"
    found.add((_pointer(path), message))


def _on_any_of(error, path, found):
    branches = error.validator_value
    for index, branch in enumerate(branches):
        if any(_VALIDATOR.is_type(error.instance, t) for t in _as_list(branch["type"])):
            for sub in error.context:
                if sub.relative_schema_path[0] == index:
                    _translate(sub, found)
            return
    types = [t for branch in branches for t in _as_list(branch["type"])]
    found.add((_pointer(path), _must_be(types)))


def _on_one_of(error, path, found):
    if isinstance(error.instance, dict):
        keys = [branch["required"][0] for branch in error.validator_value]
        found.add(
            (_pointer(path), f"exactly one of {keys[0]} or {keys[1]} is required")
        )


_HANDLERS = {
    "additionalProperties": _on_additional_properties,
    "required": _on_required,
    "type": _on_type,
    "enum": _on_enum,
    "const": _on_const,
    "pattern": _on_name_rule,
    "maxLength": _on_name_rule,
    "minLength": _on_not_empty,
    "minProperties": _on_not_empty,
    "minItems": _on_min_items,
    "maxItems": _on_max_items,
    "minimum": _on_range,
    "maximum": _on_range,
    "anyOf": _on_any_of,
    "oneOf": _on_one_of,
}


def _translate(error, found):
    _HANDLERS[error.validator](error, list(error.absolute_path), found)


def _check_entity_columns(data, found):
    entities = data.get("entities") if isinstance(data, dict) else None
    if isinstance(entities, list):
        for index, entity in enumerate(entities):
            if (
                isinstance(entity, dict)
                and isinstance(entity.get("columns"), list)
                and len(entity["columns"]) == 0
                and not entity.get("templates")
            ):
                found.add(
                    (_pointer(["entities", index, "columns"]), "columns must not be empty")
                )


def validate(data):
    """Return the list of SchemaIssue for one parsed model file; empty means valid."""
    if data is None:
        return [SchemaIssue("", "file is empty")]
    found = set()
    for error in _VALIDATOR.iter_errors(data):
        _translate(error, found)
    _check_entity_columns(data, found)
    return [SchemaIssue(pointer, message) for pointer, message in sorted(found)]
