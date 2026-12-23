"""Model schema: structural validation of version-1 model files.

Checks one parsed model file against the version-1 JSON Schema and reports
every violation with the JSON Pointer of the offending value; also publishes
that schema for editors.
"""

from dataclasses import dataclass

import jsonschema


SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"

NAME = r"^[A-Za-z_][A-Za-z0-9_$]*$"
REF = (
    r"^\s*(ref\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*"
    r"(,\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*)?\)"
    r"|source\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*,"
    r"\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*\))\s*$"
)
CODE = r"^[a-z][a-z0-9_]*$"
IMPORT_PATH = (
    r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
)
PATH = (
    r"^(/([A-Za-z0-9._~-]+|\{[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*\}))+$"
)
SHAPE_NAME = r"^[A-Z][A-Za-z0-9]*$"
FIELD_NAME = r"^[A-Za-z][A-Za-z0-9_]*$"
COLUMN_REF = r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$"
SORT_NAME = r"^-?[A-Za-z_][A-Za-z0-9_$]*$"

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
REFERENTIAL_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]
RESOURCE_ACCESS = ["public", "signed_in", "owner"]
ROUTE_ACCESS = ["public", "signed_in"]
METHODS = ["get", "post", "put", "patch", "delete"]


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


# ---------------------------------------------------------------------------
# Schema construction
# ---------------------------------------------------------------------------


def _obj(properties, required=()):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


def _string():
    return {"type": "string"}


def _boolean():
    return {"type": "boolean"}


def _mapping():
    return {"type": "object"}


def _string_list():
    return {"type": "array", "items": _string()}


def _name():
    return {"type": "string", "pattern": NAME, "maxLength": 128}


def _name_list():
    return {"type": "array", "items": _name()}


def _non_empty_name_list():
    return {"type": "array", "items": _name(), "minItems": 1}


def _ref():
    return {"type": "string", "pattern": REF}


def _code():
    return {"type": "string", "pattern": CODE}


def _import_path():
    return {"type": "string", "pattern": IMPORT_PATH}


def _path():
    return {"type": "string", "pattern": PATH}


def _scalar_list():
    return {
        "type": "array",
        "items": {"type": ["string", "number", "boolean", "null"]},
    }


def _column():
    return _obj(
        {
            "name": _name(),
            "type": _string(),
            "domain": _name(),
            "nullable": _boolean(),
            "default": {
                "type": ["string", "number", "boolean", "object"],
                "properties": {"sql": _string()},
                "required": ["sql"],
                "additionalProperties": False,
            },
            "identity": _boolean(),
            "primary_key": _boolean(),
            "unique": _boolean(),
            "references": _ref(),
            "description": _string(),
            "classification": {"enum": list(CLASSIFICATIONS)},
            "tags": _string_list(),
            "accepted_values": _scalar_list(),
            "meta": _mapping(),
            "renamed_from": _name(),
        },
        ["name"],
    )


def _columns():
    return {"type": "array", "items": _column()}


def _primary_key():
    return {
        "type": ["array", "object"],
        "items": _name(),
        "properties": {
            "columns": _name_list(),
            "enforcement": {"enum": list(ENFORCEMENTS)},
            "name": _name(),
        },
        "required": ["columns"],
        "additionalProperties": False,
    }


def _unique_keys():
    return {
        "type": "array",
        "items": _obj(
            {
                "name": _name(),
                "columns": _non_empty_name_list(),
                "enforcement": {"enum": list(ENFORCEMENTS)},
            },
            ["columns"],
        ),
    }


def _foreign_keys():
    return {
        "type": "array",
        "items": _obj(
            {
                "name": _name(),
                "columns": _name_list(),
                "references": _ref(),
                "referenced_columns": _name_list(),
                "on_delete": {"enum": list(REFERENTIAL_ACTIONS)},
                "on_update": {"enum": list(REFERENTIAL_ACTIONS)},
                "cardinality": {"enum": list(CARDINALITIES)},
                "optional": _boolean(),
                "enforcement": {"enum": list(ENFORCEMENTS)},
            },
            ["columns", "references"],
        ),
    }


def _checks():
    return {
        "type": "array",
        "items": _obj(
            {
                "name": _name(),
                "expression": _string(),
                "enforcement": {"enum": list(ENFORCEMENTS)},
            },
            ["expression"],
        ),
    }


def _indexes():
    return {
        "type": "array",
        "items": _obj(
            {"name": _name(), "columns": _name_list(), "unique": _boolean()},
            ["columns"],
        ),
    }


def _grants():
    return {
        "type": "array",
        "items": _obj(
            {
                "privilege": {"enum": list(PRIVILEGES)},
                "to": {"type": "array", "items": _string(), "minItems": 1},
            },
            ["privilege", "to"],
        ),
    }


def _entity():
    return _obj(
        {
            "name": _name(),
            "schema": _name(),
            "description": _string(),
            "subject_area": _string(),
            "tags": _string_list(),
            "owner": _string(),
            "meta": _mapping(),
            "templates": _name_list(),
            "columns": _columns(),
            "primary_key": _primary_key(),
            "unique_keys": _unique_keys(),
            "foreign_keys": _foreign_keys(),
            "checks": _checks(),
            "indexes": _indexes(),
            "physical": {"type": "object", "additionalProperties": _mapping()},
            "grants": _grants(),
            "renamed_from": _name(),
            "enabled": _boolean(),
        },
        ["name", "columns"],
    )


def _domain():
    return _obj(
        {
            "name": _name(),
            "type": _string(),
            "nullable": _boolean(),
            "description": _string(),
            "classification": {"enum": list(CLASSIFICATIONS)},
            "tags": _string_list(),
            "accepted_values": _scalar_list(),
            "checks": _string_list(),
        },
        ["name", "type"],
    )


def _template():
    return _obj(
        {
            "name": _name(),
            "columns": {"type": "array", "items": _column(), "minItems": 1},
        },
        ["name", "columns"],
    )


def _source():
    return _obj(
        {
            "name": _name(),
            "database": _string(),
            "schema": _string(),
            "description": _string(),
            "tables": {
                "type": "array",
                "items": _obj(
                    {
                        "name": _name(),
                        "description": _string(),
                        "columns": _columns(),
                        "primary_key": _primary_key(),
                        "unique_keys": _unique_keys(),
                    },
                    ["name"],
                ),
            },
        },
        ["name", "schema"],
    )


def _field():
    return {
        "type": ["string", "array", "object"],
        "items": _string(),
        "minItems": 1,
        "maxItems": 1,
        "properties": {
            "type": {
                "type": ["string", "array"],
                "items": _string(),
                "minItems": 1,
                "maxItems": 1,
            },
            "column": {"type": "string", "pattern": COLUMN_REF},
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
        "additionalProperties": False,
    }


def _operation(extra, required=()):
    properties = {
        "access": {"enum": list(RESOURCE_ACCESS)},
        "guard": _import_path(),
    }
    properties.update(extra)
    return _obj(properties, required)


def _resource():
    return _obj(
        {
            "entity": _ref(),
            "path": _path(),
            "key": {
                "type": ["string", "array"],
                "pattern": NAME,
                "maxLength": 128,
                "items": _name(),
                "minItems": 1,
            },
            "columns": _non_empty_name_list(),
            "access": {"enum": list(RESOURCE_ACCESS)},
            "guard": _import_path(),
            "owner": _name(),
            "operations": {
                "type": "object",
                "minProperties": 1,
                "properties": {
                    "list": _operation(
                        {
                            "filters": _name_list(),
                            "sort": {
                                "type": "array",
                                "items": {
                                    "type": "string",
                                    "pattern": SORT_NAME,
                                    "maxLength": 129,
                                },
                            },
                            "page_size": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 200,
                            },
                        }
                    ),
                    "get": _operation({}),
                    "create": _operation(
                        {"columns": _non_empty_name_list(), "conflict": _code()},
                        ["columns"],
                    ),
                    "update": _operation(
                        {"columns": _non_empty_name_list()}, ["columns"]
                    ),
                    "delete": _operation({}),
                },
                "additionalProperties": False,
            },
        },
        ["entity", "path", "operations"],
    )


def _route():
    return _obj(
        {
            "name": _code(),
            "method": {"enum": list(METHODS)},
            "path": _path(),
            "handler": _import_path(),
            "access": {"enum": list(ROUTE_ACCESS)},
            "guard": _import_path(),
            "lock": _ref(),
            "body": {"type": "string", "pattern": SHAPE_NAME},
            "query": {
                "type": "object",
                "propertyNames": {"pattern": FIELD_NAME},
                "additionalProperties": _field(),
            },
            "response": {
                "type": ["string", "array"],
                "pattern": SHAPE_NAME,
                "items": {"type": "string", "pattern": SHAPE_NAME},
                "minItems": 1,
                "maxItems": 1,
            },
            "status": {"type": "integer", "minimum": 200, "maximum": 299},
            "refusals": {
                "type": "object",
                "propertyNames": {"pattern": CODE},
                "additionalProperties": {
                    "type": "integer",
                    "minimum": 400,
                    "maximum": 499,
                },
            },
        },
        ["name", "method", "path", "handler"],
    )


def _api():
    return _obj(
        {
            "title": _string(),
            "current_user": _obj({"entity": _ref()}, ["entity"]),
            "not_found": {
                "type": "object",
                "propertyNames": {"pattern": NAME, "maxLength": 128},
                "additionalProperties": _code(),
            },
            "max_body_bytes": {"type": "integer", "minimum": 1},
            "resources": {"type": "array", "items": _resource()},
            "routes": {"type": "array", "items": _route()},
            "shapes": {
                "type": "object",
                "propertyNames": {"pattern": SHAPE_NAME},
                "additionalProperties": {
                    "type": "object",
                    "minProperties": 1,
                    "propertyNames": {"pattern": FIELD_NAME},
                    "additionalProperties": _field(),
                },
            },
        }
    )


def json_schema():
    return {
        "$schema": SCHEMA_DIALECT,
        "$id": SCHEMA_ID,
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "entities": {"type": "array", "items": _entity()},
            "domains": {"type": "array", "items": _domain()},
            "templates": {"type": "array", "items": _template()},
            "sources": {"type": "array", "items": _source()},
            "api": _api(),
        },
        "required": ["version"],
        "additionalProperties": False,
    }


# ---------------------------------------------------------------------------
# Error translation
# ---------------------------------------------------------------------------

_TYPE_WORDS = {
    "string": "a string",
    "integer": "a integer",
    "number": "a number",
    "boolean": "a boolean",
    "array": "a list",
    "object": "a mapping",
    "null": "null",
}

_PATTERN_WORDS = {
    NAME: "invalid name",
    REF: "invalid reference",
    PATH: "invalid path",
    IMPORT_PATH: "invalid import path",
    CODE: "invalid code",
    SHAPE_NAME: "invalid name",
    FIELD_NAME: "invalid name",
    COLUMN_REF: "invalid column reference",
    SORT_NAME: "invalid name",
}


def _type_issue(error, path):
    expected = error.validator_value
    kinds = [expected] if isinstance(expected, str) else list(expected)
    words = [_TYPE_WORDS[kind] for kind in kinds]
    if len(words) == 1:
        return [(path, "must be " + words[0])]
    return [(path, "must be " + ", ".join(words[:-1]) + " or " + words[-1])]


def _additional_issue(error, path):
    known = error.schema["properties"]
    return [
        (path + [key], f"unknown key {key}")
        for key in error.instance
        if key not in known
    ]


def _required_issue(error, path):
    return [
        (path, f"missing required key {key}")
        for key in error.validator_value
        if key not in error.instance
    ]


def _enum_issue(error, path):
    values = ", ".join(str(value) for value in error.validator_value)
    return [(path, f"must be one of {values}")]


def _const_issue(error, path):
    return [(path, "version must be 1")]


def _pattern_issue(error, path):
    words = _PATTERN_WORDS[error.validator_value]
    if error.validator_value == CODE and list(error.absolute_path)[-1:] == ["name"]:
        words = "invalid name"
    return [(path, f"{words} {error.instance}")]


def _max_length_issue(error, path):
    return [(path, f"invalid name {error.instance}")]


def _range_issue(error, path):
    schema = error.schema
    if "maximum" in schema:
        return [(path, f"must be between {schema['minimum']} and {schema['maximum']}")]
    return [(path, f"must be at least {schema['minimum']}")]


def _items_issue(error, path):
    if error.schema.get("maxItems") == 1:
        return [(path, "must have exactly one item")]
    return [(path, "must not be empty")]


def _min_properties_issue(error, path):
    return [(path, "must not be empty")]


_HANDLERS = {
    "type": _type_issue,
    "additionalProperties": _additional_issue,
    "required": _required_issue,
    "enum": _enum_issue,
    "const": _const_issue,
    "pattern": _pattern_issue,
    "maxLength": _max_length_issue,
    "minimum": _range_issue,
    "maximum": _range_issue,
    "minItems": _items_issue,
    "maxItems": _items_issue,
    "minProperties": _min_properties_issue,
}


def _pointer(parts):
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in parts
    )


# ---------------------------------------------------------------------------
# Checks beyond the schema
# ---------------------------------------------------------------------------


def _items(value):
    if isinstance(value, list):
        return list(enumerate(value))
    return []


def _check_columns(columns, base, found):
    for index, column in _items(columns):
        if isinstance(column, dict) and (("type" in column) == ("domain" in column)):
            found.append(
                (base + [index], "exactly one of type or domain is required")
            )


def _check_fields(fields, base, found):
    if isinstance(fields, dict):
        for field_name, field in fields.items():
            if isinstance(field, dict) and (("type" in field) == ("column" in field)):
                found.append(
                    (base + [field_name], "exactly one of type or column is required")
                )


def _extra_issues(data):
    found = []
    if not isinstance(data, dict):
        return found
    for i, entity in _items(data.get("entities")):
        if isinstance(entity, dict):
            columns = entity.get("columns")
            base = ["entities", i, "columns"]
            if columns == [] and not entity.get("templates"):
                found.append((base, "columns must not be empty"))
            _check_columns(columns, base, found)
    for i, template in _items(data.get("templates")):
        if isinstance(template, dict):
            _check_columns(template.get("columns"), ["templates", i, "columns"], found)
    for i, source in _items(data.get("sources")):
        if isinstance(source, dict):
            for k, table in _items(source.get("tables")):
                if isinstance(table, dict):
                    _check_columns(
                        table.get("columns"),
                        ["sources", i, "tables", k, "columns"],
                        found,
                    )
    api = data.get("api")
    if isinstance(api, dict):
        shapes = api.get("shapes")
        if isinstance(shapes, dict):
            for shape_name, fields in shapes.items():
                _check_fields(fields, ["api", "shapes", shape_name], found)
        for r, route in _items(api.get("routes")):
            if isinstance(route, dict):
                _check_fields(route.get("query"), ["api", "routes", r, "query"], found)
    return found


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def validate(data):
    if data is None:
        return [SchemaIssue(pointer="", message="file is empty")]
    validator = jsonschema.Draft202012Validator(json_schema())
    found = []
    for error in validator.iter_errors(data):
        path = list(error.absolute_path)
        schema_path = list(error.relative_schema_path)
        if schema_path[-2:-1] == ["propertyNames"]:
            path.append(error.instance)
        found.extend(_HANDLERS[error.validator](error, path))
    found.extend(_extra_issues(data))
    unique = {(_pointer(parts), message) for parts, message in found}
    return [
        SchemaIssue(pointer=pointer, message=message)
        for pointer, message in sorted(unique)
    ]
