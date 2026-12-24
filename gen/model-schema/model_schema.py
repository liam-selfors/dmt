"""Structural validation of dmt model files (format version 1).

``json_schema()`` publishes the version-1 model file structure as a JSON
Schema (Draft 2020-12) document; ``validate(data)`` checks one parsed model
file against it and reports every violation as a ``SchemaIssue``.
"""
from __future__ import annotations

from dataclasses import dataclass

import jsonschema

__all__ = ["SchemaIssue", "json_schema", "validate"]

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_ID = "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"

NAME_RE = r"^[A-Za-z_][A-Za-z0-9_$]*$"
REF_RE = (
    r"""^\s*(ref\(\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*(,\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*)?\)"""
    r"""|source\(\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*,\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*\))\s*$"""
)
CODE_RE = r"^[a-z][a-z0-9_]*$"
# Same language as CODE_RE; the distinct text lets a failure be worded as a name.
ROUTE_NAME_RE = r"^[a-z][0-9a-z_]*$"
IMPORT_RE = r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
PATH_RE = r"^(/([A-Za-z0-9._~-]+|\{[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*\}))+$"
SHAPE_RE = r"^[A-Z][A-Za-z0-9]*$"
FIELD_RE = r"^[A-Za-z][A-Za-z0-9_]*$"
SORT_RE = r"^-?[A-Za-z_][A-Za-z0-9_$]*$"
COLUMN_REF_RE = r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$"

_PATTERN_WORDS = {
    NAME_RE: "invalid name",
    REF_RE: "invalid reference",
    CODE_RE: "invalid code",
    ROUTE_NAME_RE: "invalid name",
    IMPORT_RE: "invalid import path",
    PATH_RE: "invalid path",
    SHAPE_RE: "invalid name",
    FIELD_RE: "invalid name",
    SORT_RE: "invalid name",
    COLUMN_REF_RE: "invalid column reference",
}

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
FK_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]
RESOURCE_ACCESS = ["public", "signed_in", "owner"]
ROUTE_ACCESS = ["public", "signed_in"]
METHODS = ["get", "post", "put", "patch", "delete"]

_TYPE_WORDS = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "array": "list",
    "object": "mapping",
}


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


# ---------------------------------------------------------------- schema


def _string():
    return {"type": "string"}


def _boolean():
    return {"type": "boolean"}


def _integer(minimum, maximum=None):
    schema = {"type": "integer", "minimum": minimum}
    if maximum is not None:
        schema["maximum"] = maximum
    return schema


def _mapping():
    return {"type": "object"}


def _pattern(regex):
    return {"type": "string", "pattern": regex}


def _name():
    return {"type": "string", "pattern": NAME_RE, "maxLength": 128}


def _ref():
    return _pattern(REF_RE)


def _enum(values):
    return {"enum": list(values)}


def _list(items):
    return {"type": "array", "items": items}


def _nonempty_list(items):
    return {"type": "array", "minItems": 1, "items": items}


def _object(properties, required=()):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


def _scalar():
    return {"type": ["string", "number", "boolean", "null"]}


def _default():
    return {
        "type": ["null", "string", "number", "boolean", "object"],
        "properties": {"sql": _string()},
        "required": ["sql"],
        "additionalProperties": False,
    }


def _column():
    return _object(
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
            "meta": _mapping(),
            "renamed_from": _name(),
        },
        ["name"],
    )


def _primary_key():
    return {
        "type": ["array", "object"],
        "items": _name(),
        "properties": {
            "columns": _list(_name()),
            "enforcement": _enum(ENFORCEMENTS),
            "name": _name(),
        },
        "required": ["columns"],
        "additionalProperties": False,
    }


def _unique_key():
    return _object(
        {
            "name": _name(),
            "columns": _nonempty_list(_name()),
            "enforcement": _enum(ENFORCEMENTS),
        },
        ["columns"],
    )


def _foreign_key():
    return _object(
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
    return _object(
        {"name": _name(), "expression": _string(), "enforcement": _enum(ENFORCEMENTS)},
        ["expression"],
    )


def _index():
    return _object(
        {"name": _name(), "columns": _list(_name()), "unique": _boolean()},
        ["columns"],
    )


def _grant():
    return _object(
        {"privilege": _enum(PRIVILEGES), "to": _nonempty_list(_string())},
        ["privilege", "to"],
    )


def _entity():
    return _object(
        {
            "name": _name(),
            "schema": _name(),
            "description": _string(),
            "subject_area": _string(),
            "tags": _list(_string()),
            "owner": _string(),
            "meta": _mapping(),
            "templates": _list(_name()),
            "columns": _list(_column()),
            "primary_key": _primary_key(),
            "unique_keys": _list(_unique_key()),
            "foreign_keys": _list(_foreign_key()),
            "checks": _list(_check()),
            "indexes": _list(_index()),
            "physical": {"type": "object", "additionalProperties": _mapping()},
            "grants": _list(_grant()),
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
            "tags": _list(_string()),
            "accepted_values": _list(_scalar()),
            "checks": _list(_string()),
        },
        ["name", "type"],
    )


def _template():
    return _object(
        {"name": _name(), "columns": _nonempty_list(_column())},
        ["name", "columns"],
    )


def _source_table():
    return _object(
        {
            "name": _name(),
            "description": _string(),
            "columns": _list(_column()),
            "primary_key": _primary_key(),
            "unique_keys": _list(_unique_key()),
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
            "tables": _list(_source_table()),
        },
        ["name", "schema"],
    )


# ------------------------------------------------------------------- api


def _field_type():
    return {"type": ["string", "array"], "minItems": 1, "maxItems": 1, "items": _string()}


def _field():
    return {
        "type": ["string", "array", "object"],
        "minItems": 1,
        "maxItems": 1,
        "items": _string(),
        "properties": {
            "type": _field_type(),
            "column": _pattern(COLUMN_REF_RE),
            "nullable": _boolean(),
            "required": _boolean(),
            "accepted_values": _nonempty_list({"type": ["string", "number", "boolean"]}),
            "min": {"type": "number"},
            "max": {"type": "number"},
        },
        "additionalProperties": False,
    }


def _fields():
    return {
        "type": "object",
        "propertyNames": {"pattern": FIELD_RE},
        "additionalProperties": _field(),
    }


def _operation(extra=None, required=()):
    properties = {"access": _enum(RESOURCE_ACCESS), "guard": _pattern(IMPORT_RE)}
    properties.update(extra or {})
    return _object(properties, required)


def _resource():
    return _object(
        {
            "entity": _ref(),
            "path": _pattern(PATH_RE),
            "key": {
                "type": ["string", "array"],
                "pattern": NAME_RE,
                "maxLength": 128,
                "minItems": 1,
                "items": _name(),
            },
            "columns": _nonempty_list(_name()),
            "access": _enum(RESOURCE_ACCESS),
            "guard": _pattern(IMPORT_RE),
            "owner": _name(),
            "operations": {
                "type": "object",
                "minProperties": 1,
                "properties": {
                    "list": _operation(
                        {
                            "filters": _list(_name()),
                            "sort": _list(_pattern(SORT_RE)),
                            "page_size": _integer(1, 200),
                        }
                    ),
                    "get": _operation(),
                    "create": _operation(
                        {"columns": _nonempty_list(_name()), "conflict": _pattern(CODE_RE)},
                        ["columns"],
                    ),
                    "update": _operation({"columns": _nonempty_list(_name())}, ["columns"]),
                    "delete": _operation(),
                },
                "additionalProperties": False,
            },
        },
        ["entity", "path", "operations"],
    )


def _route():
    return _object(
        {
            "name": _pattern(ROUTE_NAME_RE),
            "method": _enum(METHODS),
            "path": _pattern(PATH_RE),
            "handler": _pattern(IMPORT_RE),
            "access": _enum(ROUTE_ACCESS),
            "guard": _pattern(IMPORT_RE),
            "lock": _ref(),
            "body": _pattern(SHAPE_RE),
            "query": _fields(),
            "response": {
                "type": ["string", "array"],
                "pattern": SHAPE_RE,
                "minItems": 1,
                "maxItems": 1,
                "items": _pattern(SHAPE_RE),
            },
            "status": _integer(200, 299),
            "refusals": {
                "type": "object",
                "propertyNames": {"pattern": CODE_RE},
                "additionalProperties": _integer(400, 499),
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
                "propertyNames": {"pattern": NAME_RE, "maxLength": 128},
                "additionalProperties": _pattern(CODE_RE),
            },
            "max_body_bytes": _integer(1),
            "resources": _list(_resource()),
            "routes": _list(_route()),
            "shapes": {
                "type": "object",
                "propertyNames": {"pattern": SHAPE_RE},
                "additionalProperties": shape,
            },
        }
    )


def json_schema() -> dict:
    schema = {"$schema": SCHEMA_DIALECT, "$id": SCHEMA_ID}
    schema.update(
        _object(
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
    return schema


# -------------------------------------------------------------- validate


def _pointer(path) -> str:
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in path
    )


def _type_message(types) -> str:
    if isinstance(types, str):
        types = [types]
    words = ["a " + _TYPE_WORDS[t] for t in types if t != "null"]
    if len(words) == 1:
        return "must be " + words[0]
    return "must be " + ", ".join(words[:-1]) + " or " + words[-1]


def _translate(error):
    path = list(error.absolute_path)
    keyword = error.validator
    schema = error.schema
    instance = error.instance
    if keyword == "additionalProperties":
        known = schema.get("properties", {})
        return [
            SchemaIssue(_pointer(path + [key]), f"unknown key {key}")
            for key in instance
            if key not in known
        ]
    if keyword == "required":
        return [
            SchemaIssue(_pointer(path), f"missing required key {key}")
            for key in error.validator_value
            if key not in instance
        ]
    if keyword == "type":
        message = _type_message(error.validator_value)
    elif keyword == "enum":
        message = "must be one of " + ", ".join(str(v) for v in error.validator_value)
    elif keyword == "const":
        message = "version must be 1"
    elif keyword in ("pattern", "maxLength"):
        if list(error.relative_schema_path)[-2:-1] == ["propertyNames"]:
            path.append(instance)
        message = f"{_PATTERN_WORDS[schema['pattern']]} {instance}"
    elif keyword in ("minimum", "maximum"):
        if "maximum" in schema:
            message = f"must be between {schema['minimum']} and {schema['maximum']}"
        else:
            message = f"must be at least {schema['minimum']}"
    elif keyword in ("minItems", "maxItems"):
        if schema.get("maxItems") == 1:
            message = "must have exactly one item"
        else:
            message = "must not be empty"
    else:  # minProperties
        message = "must not be empty"
    return [SchemaIssue(_pointer(path), message)]


def _list_items(value):
    return [(i, item) for i, item in enumerate(value) if isinstance(item, dict)] if isinstance(value, list) else []


def _mapping_items(value):
    return [(k, item) for k, item in value.items() if isinstance(item, dict)] if isinstance(value, dict) else []


def _check_columns(columns, path, issues):
    for i, column in _list_items(columns):
        if ("type" in column) == ("domain" in column):
            issues.add(
                SchemaIssue(_pointer(path + [i]), "exactly one of type or domain is required")
            )


def _check_fields(fields, path, issues):
    for key, field in _mapping_items(fields):
        if ("type" in field) == ("column" in field):
            issues.add(
                SchemaIssue(_pointer(path + [key]), "exactly one of type or column is required")
            )


def _additional_checks(data, issues):
    doc = data if isinstance(data, dict) else {}
    for i, entity in _list_items(doc.get("entities")):
        path = ["entities", i, "columns"]
        _check_columns(entity.get("columns"), path, issues)
        if entity.get("columns") == [] and not entity.get("templates"):
            issues.add(SchemaIssue(_pointer(path), "columns must not be empty"))
    for i, template in _list_items(doc.get("templates")):
        _check_columns(template.get("columns"), ["templates", i, "columns"], issues)
    for i, source in _list_items(doc.get("sources")):
        for k, table in _list_items(source.get("tables")):
            _check_columns(table.get("columns"), ["sources", i, "tables", k, "columns"], issues)
    api = doc.get("api")
    api = api if isinstance(api, dict) else {}
    for name, shape in _mapping_items(api.get("shapes")):
        _check_fields(shape, ["api", "shapes", name], issues)
    for i, route in _list_items(api.get("routes")):
        _check_fields(route.get("query"), ["api", "routes", i, "query"], issues)


def validate(data) -> list:
    if data is None:
        return [SchemaIssue("", "file is empty")]
    validator = jsonschema.Draft202012Validator(json_schema())
    issues = set()
    for error in validator.iter_errors(data):
        issues.update(_translate(error))
    _additional_checks(data, issues)
    return sorted(issues, key=lambda issue: (issue.pointer, issue.message))
