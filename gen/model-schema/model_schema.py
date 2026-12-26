"""Structural validation of version-1 dmt model files (comp-model-schema)."""

from dataclasses import dataclass

import jsonschema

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
CODE_PATTERN = r"^[a-z][a-z0-9_]*$"
IMPORT_PATH_PATTERN = (
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
)
PATH_PATTERN = (
    r"^(/([A-Za-z0-9._~-]+|\{[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*\}))+$"
)
SHAPE_NAME_PATTERN = r"^[A-Z][A-Za-z0-9]*$"
FIELD_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_]*$"
SORT_PATTERN = r"^-?[A-Za-z_][A-Za-z0-9_$]*$"
COLUMN_REFERENCE_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$"

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
REFERENTIAL_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]
ADAPTER_TYPES = [
    "snowflake", "bigquery", "redshift", "databricks", "sqlserver",
    "synapse", "fabric", "postgres", "oracle", "duckdb",
]
RESOURCE_ACCESS = ["public", "signed_in", "owner"]
ROUTE_ACCESS = ["public", "signed_in"]
HTTP_METHODS = ["get", "post", "put", "patch", "delete"]


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


# ---------------------------------------------------------------- schema


def _string():
    return {"type": "string"}


def _boolean():
    return {"type": "boolean"}


def _mapping():
    return {"type": "object"}


def _strings():
    return {"type": "array", "items": _string()}


def _name():
    return {"type": "string", "pattern": NAME_PATTERN, "maxLength": NAME_MAX_LENGTH}


def _names():
    return {"type": "array", "items": _name()}


def _non_empty_names():
    return {"type": "array", "items": _name(), "minItems": 1}


def _ref():
    return {"type": "string", "pattern": REF_PATTERN}


def _code():
    return {"type": "string", "pattern": CODE_PATTERN}


def _import_path():
    return {"type": "string", "pattern": IMPORT_PATH_PATTERN}


def _path():
    return {"type": "string", "pattern": PATH_PATTERN}


def _shape_name():
    return {"type": "string", "pattern": SHAPE_NAME_PATTERN}


def _enum(values):
    return {"enum": list(values)}


def _list_of(item):
    return {"type": "array", "items": item}


def _object(properties, required):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def _exactly_one(first, second):
    return {
        "if": {"type": "object"},
        "then": {"oneOf": [{"required": [first]}, {"required": [second]}]},
    }


def _accepted_values():
    return _list_of({"type": ["string", "number", "boolean", "null"]})


def _primary_key():
    return {
        "type": ["array", "object"],
        "items": _name(),
        "properties": {
            "columns": _names(),
            "enforcement": _enum(ENFORCEMENTS),
            "name": _name(),
        },
        "required": ["columns"],
        "additionalProperties": False,
    }


def _column():
    schema = _object(
        {
            "name": _name(),
            "type": _string(),
            "domain": _name(),
            "nullable": _boolean(),
            "default": {
                "type": ["null", "string", "number", "boolean", "object"],
                "properties": {"sql": _string()},
                "required": ["sql"],
                "additionalProperties": False,
            },
            "identity": _boolean(),
            "primary_key": _boolean(),
            "unique": _boolean(),
            "references": _ref(),
            "description": _string(),
            "classification": _enum(CLASSIFICATIONS),
            "tags": _strings(),
            "accepted_values": _accepted_values(),
            "meta": _mapping(),
            "renamed_from": _name(),
        },
        ["name"],
    )
    schema.update(_exactly_one("type", "domain"))
    return schema


def _unique_key():
    return _object({"name": _name(), "columns": _non_empty_names()}, ["columns"])


def _foreign_key():
    return _object(
        {
            "name": _name(),
            "columns": _names(),
            "references": _ref(),
            "referenced_columns": _names(),
            "on_delete": _enum(REFERENTIAL_ACTIONS),
            "on_update": _enum(REFERENTIAL_ACTIONS),
            "cardinality": _enum(CARDINALITIES),
            "optional": _boolean(),
            "enforcement": _enum(ENFORCEMENTS),
        },
        ["columns", "references"],
    )


def _check():
    return _object(
        {"name": _name(), "expression": _string(), "enforcement": _enum(ENFORCEMENTS)},
        ["expression"],
    )


def _index():
    return _object(
        {
            "name": _name(),
            "columns": _names(),
            "unique": _boolean(),
            "postgres": _object(
                {
                    "method": {"type": "string", "minLength": 1},
                    "opclass": _list_of({"type": ["string", "null"], "minLength": 1}),
                },
                [],
            ),
        },
        ["columns"],
    )


def _grant():
    return _object(
        {
            "privilege": _enum(PRIVILEGES),
            "to": {"type": "array", "items": _string(), "minItems": 1},
        },
        ["privilege", "to"],
    )


def _entity():
    return _object(
        {
            "name": _name(),
            "schema": _name(),
            "description": _string(),
            "subject_area": _string(),
            "tags": _strings(),
            "owner": _string(),
            "meta": _mapping(),
            "templates": _names(),
            "columns": _list_of(_column()),
            "primary_key": _primary_key(),
            "unique_keys": _list_of(_unique_key()),
            "foreign_keys": _list_of(_foreign_key()),
            "checks": _list_of(_check()),
            "indexes": _list_of(_index()),
            "physical": _object({t: _mapping() for t in ADAPTER_TYPES}, []),
            "grants": _list_of(_grant()),
            "renamed_from": _name(),
            "enabled": _boolean(),
        },
        ["name", "columns"],
    )


def _domain():
    return _object(
        {
            "name": _name(),
            "type": _string(),
            "nullable": _boolean(),
            "description": _string(),
            "classification": _enum(CLASSIFICATIONS),
            "tags": _strings(),
            "accepted_values": _accepted_values(),
            "checks": _strings(),
        },
        ["name", "type"],
    )


def _template():
    return _object(
        {
            "name": _name(),
            "columns": {"type": "array", "items": _column(), "minItems": 1},
        },
        ["name", "columns"],
    )


def _source_table():
    return _object(
        {
            "name": _name(),
            "description": _string(),
            "columns": _list_of(_column()),
            "primary_key": _primary_key(),
            "unique_keys": _list_of(_unique_key()),
        },
        ["name"],
    )


def _source():
    return _object(
        {
            "name": _name(),
            "database": _string(),
            "schema": _string(),
            "description": _string(),
            "tables": _list_of(_source_table()),
        },
        ["name", "schema"],
    )


def _one_type_form():
    return {"type": ["string", "array"], "items": _string(), "minItems": 1, "maxItems": 1}


def _field():
    schema = {
        "type": ["string", "array", "object"],
        "items": _string(),
        "minItems": 1,
        "maxItems": 1,
        "properties": {
            "type": _one_type_form(),
            "column": {"type": "string", "pattern": COLUMN_REFERENCE_PATTERN},
            "nullable": _boolean(),
            "required": _boolean(),
            "accepted_values": {
                "type": "array",
                "items": {"type": ["string", "number", "boolean"]},
                "minItems": 1,
            },
            "min": {"type": "number"},
            "max": {"type": "number"},
        },
        "required": [],
        "additionalProperties": False,
    }
    schema.update(_exactly_one("type", "column"))
    return schema


def _fields():
    return {
        "type": "object",
        "propertyNames": {"pattern": FIELD_NAME_PATTERN},
        "additionalProperties": _field(),
    }


def _operation(extra, required):
    properties = {"access": _enum(RESOURCE_ACCESS), "guard": _import_path()}
    properties.update(extra)
    return _object(properties, required)


def _resource():
    return _object(
        {
            "entity": _ref(),
            "path": _path(),
            "key": {
                "type": ["string", "array"],
                "pattern": NAME_PATTERN,
                "maxLength": NAME_MAX_LENGTH,
                "items": _name(),
                "minItems": 1,
            },
            "columns": _non_empty_names(),
            "access": _enum(RESOURCE_ACCESS),
            "guard": _import_path(),
            "owner": _name(),
            "operations": {
                "type": "object",
                "properties": {
                    "list": _operation(
                        {
                            "filters": _names(),
                            "sort": _list_of({"type": "string", "pattern": SORT_PATTERN}),
                            "page_size": {"type": "integer", "minimum": 1, "maximum": 200},
                        },
                        [],
                    ),
                    "get": _operation({}, []),
                    "create": _operation(
                        {"columns": _non_empty_names(), "conflict": _code()}, ["columns"]
                    ),
                    "update": _operation({"columns": _non_empty_names()}, ["columns"]),
                    "delete": _operation({}, []),
                },
                "additionalProperties": False,
                "minProperties": 1,
            },
        },
        ["entity", "path", "operations"],
    )


def _route():
    return _object(
        {
            "name": {"type": "string", "pattern": CODE_PATTERN},
            "method": _enum(HTTP_METHODS),
            "path": _path(),
            "handler": _import_path(),
            "access": _enum(ROUTE_ACCESS),
            "guard": _import_path(),
            "lock": _ref(),
            "body": _shape_name(),
            "query": _fields(),
            "response": {
                "type": ["string", "array"],
                "pattern": SHAPE_NAME_PATTERN,
                "items": _shape_name(),
                "minItems": 1,
                "maxItems": 1,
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
    return _object(
        {
            "title": _string(),
            "current_user": _object({"entity": _ref()}, ["entity"]),
            "not_found": {
                "type": "object",
                "propertyNames": {"pattern": NAME_PATTERN, "maxLength": NAME_MAX_LENGTH},
                "additionalProperties": _code(),
            },
            "max_body_bytes": {"type": "integer", "minimum": 1},
            "resources": _list_of(_resource()),
            "routes": _list_of(_route()),
            "shapes": {
                "type": "object",
                "propertyNames": {"pattern": SHAPE_NAME_PATTERN},
                "additionalProperties": shape,
            },
        },
        [],
    )


def json_schema():
    schema = {"$schema": SCHEMA_DIALECT, "$id": SCHEMA_ID, "title": "dmt model file (version 1)"}
    schema.update(
        _object(
            {
                "version": {"const": 1},
                "entities": _list_of(_entity()),
                "domains": _list_of(_domain()),
                "templates": _list_of(_template()),
                "sources": _list_of(_source()),
                "api": _api(),
            },
            ["version"],
        )
    )
    return schema


# ------------------------------------------------------------ validation

_TYPE_WORDS = {
    "string": "a string",
    "integer": "a integer",
    "number": "a number",
    "boolean": "a boolean",
    "array": "a list",
    "object": "a mapping",
}

_PATTERN_WORDS = {
    NAME_PATTERN: "invalid name",
    REF_PATTERN: "invalid reference",
    CODE_PATTERN: "invalid code",
    IMPORT_PATH_PATTERN: "invalid import path",
    PATH_PATTERN: "invalid path",
    SHAPE_NAME_PATTERN: "invalid name",
    FIELD_NAME_PATTERN: "invalid name",
    SORT_PATTERN: "invalid name",
    COLUMN_REFERENCE_PATTERN: "invalid column reference",
}


def _pointer(path):
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in path
    )


def _type_message(error, path):
    types = error.validator_value
    if isinstance(types, str):
        types = [types]
    words = [_TYPE_WORDS[t] for t in types if t != "null"]
    if len(words) == 1:
        return [(path, "must be " + words[0])]
    return [(path, "must be " + ", ".join(words[:-1]) + " or " + words[-1])]


def _enum_message(error, path):
    return [(path, "must be one of " + ", ".join(str(v) for v in error.validator_value))]


def _const_message(error, path):
    return [(path, "version must be 1")]


def _pattern_message(error, path):
    words = _PATTERN_WORDS[error.validator_value]
    if error.validator_value == CODE_PATTERN and path and path[-1] == "name":
        words = "invalid name"
    return [(path, "%s %s" % (words, error.instance))]


def _max_length_message(error, path):
    return [(path, "invalid name %s" % error.instance)]


def _not_empty_message(error, path):
    return [(path, "must not be empty")]


def _min_items_message(error, path):
    if error.schema.get("maxItems") == 1:
        return [(path, "must have exactly one item")]
    return [(path, "must not be empty")]


def _max_items_message(error, path):
    return [(path, "must have exactly one item")]


def _range_message(error, path):
    low = error.schema["minimum"]
    if "maximum" in error.schema:
        return [(path, "must be between %s and %s" % (low, error.schema["maximum"]))]
    return [(path, "must be at least %s" % low)]


def _required_message(error, path):
    return [
        (path, "missing required key %s" % key)
        for key in error.validator_value
        if key not in error.instance
    ]


def _unknown_key_message(error, path):
    known = error.schema.get("properties", {})
    return [
        (path + [key], "unknown key %s" % key) for key in error.instance if key not in known
    ]


def _exactly_one_message(error, path):
    keys = [branch["required"][0] for branch in error.validator_value]
    return [(path, "exactly one of %s or %s is required" % (keys[0], keys[1]))]


_HANDLERS = {
    "type": _type_message,
    "enum": _enum_message,
    "const": _const_message,
    "pattern": _pattern_message,
    "maxLength": _max_length_message,
    "minLength": _not_empty_message,
    "minItems": _min_items_message,
    "maxItems": _max_items_message,
    "minProperties": _not_empty_message,
    "minimum": _range_message,
    "maximum": _range_message,
    "required": _required_message,
    "additionalProperties": _unknown_key_message,
    "oneOf": _exactly_one_message,
}


def _translate(error):
    path = list(error.absolute_path)
    found = _HANDLERS[error.validator](error, path)
    if len(error.schema_path) >= 2 and error.schema_path[-2] == "propertyNames":
        return [(_pointer(path + [error.instance]), message) for _, message in found]
    return [(_pointer(where), message) for where, message in found]


def _empty_entity_columns(data):
    found = []
    entities = data.get("entities") if isinstance(data, dict) else None
    if isinstance(entities, list):
        for index, entity in enumerate(entities):
            if (
                isinstance(entity, dict)
                and entity.get("columns") == []
                and not entity.get("templates")
            ):
                found.append(
                    (_pointer(["entities", index, "columns"]), "columns must not be empty")
                )
    return found


def validate(data):
    if data is None:
        return [SchemaIssue("", "file is empty")]
    validator = jsonschema.Draft202012Validator(json_schema())
    found = set()
    for error in validator.iter_errors(data):
        found.update(_translate(error))
    found.update(_empty_entity_columns(data))
    return [SchemaIssue(pointer, message) for pointer, message in sorted(found)]
