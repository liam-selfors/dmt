"""Structural validation of version-1 dmt model files.

Exposes ``validate(data)`` and ``json_schema()`` together with the
``SchemaIssue`` frozen dataclass.
"""

from dataclasses import dataclass

import jsonschema

__all__ = ["SchemaIssue", "validate", "json_schema"]

NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*$"
NAME_MAX_LENGTH = 128
REF_PATTERN = (
    r"^\s*(ref\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*"
    r"(,\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*)?\)"
    r"|source\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*,\s*"
    r"['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*\))\s*$"
)

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
REFERENTIAL_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]

_TYPE_WORDS = {
    "string": "string",
    "integer": "integer",
    "boolean": "boolean",
    "array": "list",
    "object": "mapping",
    "number": "number",
    "null": "null",
}


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


def _ref(name):
    return {"$ref": "#/$defs/" + name}


def _list_of(item):
    return {"type": "array", "items": item}


def _closed(properties, required=()):
    schema = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(required)
    return schema


def json_schema():
    string = {"type": "string"}
    boolean = {"type": "boolean"}
    mapping = {"type": "object"}
    string_list = _list_of({"type": "string"})
    name_list = _list_of(_ref("name"))

    defs = {
        "name": {
            "type": "string",
            "pattern": NAME_PATTERN,
            "maxLength": NAME_MAX_LENGTH,
        },
        "ref": {"type": "string", "pattern": REF_PATTERN},
        "classification": {"enum": list(CLASSIFICATIONS)},
        "referential_action": {"enum": list(REFERENTIAL_ACTIONS)},
        "cardinality": {"enum": list(CARDINALITIES)},
        "enforcement": {"enum": list(ENFORCEMENTS)},
        "privilege": {"enum": list(PRIVILEGES)},
        "accepted_values": _list_of(
            {"type": ["string", "number", "boolean", "null"]}
        ),
        "primary_key": {
            "if": {"type": "array"},
            "then": _list_of(_ref("name")),
            "else": _closed(
                {
                    "columns": _list_of(_ref("name")),
                    "enforcement": _ref("enforcement"),
                    "name": _ref("name"),
                },
                required=["columns"],
            ),
        },
        "column": _closed(
            {
                "name": _ref("name"),
                "type": dict(string),
                "domain": _ref("name"),
                "nullable": dict(boolean),
                "default": dict(string),
                "identity": dict(boolean),
                "primary_key": dict(boolean),
                "unique": dict(boolean),
                "references": _ref("ref"),
                "description": dict(string),
                "classification": _ref("classification"),
                "tags": dict(string_list, items=dict(string)),
                "accepted_values": _ref("accepted_values"),
                "meta": dict(mapping),
                "renamed_from": _ref("name"),
            },
            required=["name"],
        ),
        "unique_key": _closed(
            {
                "name": _ref("name"),
                "columns": {
                    "type": "array",
                    "items": _ref("name"),
                    "minItems": 1,
                },
                "enforcement": _ref("enforcement"),
            },
            required=["columns"],
        ),
        "foreign_key": _closed(
            {
                "name": _ref("name"),
                "columns": _list_of(_ref("name")),
                "references": _ref("ref"),
                "referenced_columns": _list_of(_ref("name")),
                "on_delete": _ref("referential_action"),
                "on_update": _ref("referential_action"),
                "cardinality": _ref("cardinality"),
                "optional": dict(boolean),
                "enforcement": _ref("enforcement"),
            },
            required=["columns", "references"],
        ),
        "check": _closed(
            {
                "name": _ref("name"),
                "expression": dict(string),
                "enforcement": _ref("enforcement"),
            },
            required=["expression"],
        ),
        "index": _closed(
            {
                "name": _ref("name"),
                "columns": _list_of(_ref("name")),
                "unique": dict(boolean),
            },
            required=["columns"],
        ),
        "grant": _closed(
            {
                "privilege": _ref("privilege"),
                "to": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
            },
            required=["privilege", "to"],
        ),
        "domain": _closed(
            {
                "name": _ref("name"),
                "type": dict(string),
                "nullable": dict(boolean),
                "description": dict(string),
                "classification": _ref("classification"),
                "tags": _list_of({"type": "string"}),
                "accepted_values": _ref("accepted_values"),
                "checks": _list_of({"type": "string"}),
            },
            required=["name", "type"],
        ),
        "template": _closed(
            {
                "name": _ref("name"),
                "columns": {
                    "type": "array",
                    "items": _ref("column"),
                    "minItems": 1,
                },
            },
            required=["name", "columns"],
        ),
        "entity": _closed(
            {
                "name": _ref("name"),
                "schema": _ref("name"),
                "description": dict(string),
                "subject_area": dict(string),
                "tags": _list_of({"type": "string"}),
                "owner": dict(string),
                "meta": dict(mapping),
                "templates": dict(name_list, items=_ref("name")),
                "columns": _list_of(_ref("column")),
                "primary_key": _ref("primary_key"),
                "unique_keys": _list_of(_ref("unique_key")),
                "foreign_keys": _list_of(_ref("foreign_key")),
                "checks": _list_of(_ref("check")),
                "indexes": _list_of(_ref("index")),
                "physical": {
                    "type": "object",
                    "additionalProperties": {"type": "object"},
                },
                "grants": _list_of(_ref("grant")),
                "renamed_from": _ref("name"),
                "enabled": dict(boolean),
            },
            required=["name", "columns"],
        ),
        "source_table": _closed(
            {
                "name": _ref("name"),
                "description": dict(string),
                "columns": _list_of(_ref("column")),
                "primary_key": _ref("primary_key"),
                "unique_keys": _list_of(_ref("unique_key")),
            },
            required=["name"],
        ),
        "source": _closed(
            {
                "name": _ref("name"),
                "database": dict(string),
                "schema": _ref("name"),
                "description": dict(string),
                "tables": _list_of(_ref("source_table")),
            },
            required=["name", "schema"],
        ),
    }

    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://dmt.dev/schemas/model-file/v1.json",
        "title": "dmt model file (format version 1)",
        "type": "object",
        "properties": {
            "version": {"const": 1},
            "entities": _list_of(_ref("entity")),
            "domains": _list_of(_ref("domain")),
            "templates": _list_of(_ref("template")),
            "sources": _list_of(_ref("source")),
        },
        "required": ["version"],
        "additionalProperties": False,
        "$defs": defs,
    }
    return schema


def _escape(token):
    return str(token).replace("~", "~0").replace("/", "~1")


def _pointer(path):
    return "".join("/" + _escape(part) for part in path)


def _type_message(expected):
    if isinstance(expected, list):
        words = " or ".join(_TYPE_WORDS[t] for t in expected)
    else:
        words = _TYPE_WORDS[expected]
    return "must be a " + words


def _issues_for_error(error):
    path = list(error.absolute_path)
    validator = error.validator
    instance = error.instance

    if validator == "additionalProperties":
        known = error.schema.get("properties", {})
        return [
            SchemaIssue(_pointer(path + [key]), "unknown key " + str(key))
            for key in instance
            if key not in known
        ]
    if validator == "required":
        return [
            SchemaIssue(_pointer(path), "missing required key " + key)
            for key in error.validator_value
            if key not in instance
        ]
    if validator == "type":
        return [SchemaIssue(_pointer(path), _type_message(error.validator_value))]
    if validator == "enum":
        values = ", ".join(str(v) for v in error.validator_value)
        return [SchemaIssue(_pointer(path), "must be one of " + values)]
    if validator == "const":
        return [SchemaIssue(_pointer(path), "version must be 1")]
    if validator == "pattern":
        if error.validator_value == REF_PATTERN:
            return [SchemaIssue(_pointer(path), "invalid reference " + instance)]
        return [SchemaIssue(_pointer(path), "invalid name " + instance)]
    if validator == "maxLength":
        return [SchemaIssue(_pointer(path), "invalid name " + instance)]
    # minItems
    return [SchemaIssue(_pointer(path), str(path[-1]) + " must not be empty")]


def _dicts(value):
    if isinstance(value, list):
        return [(i, item) for i, item in enumerate(value) if isinstance(item, dict)]
    return []


def _column_issues(columns, base):
    issues = []
    for k, column in _dicts(columns):
        if ("type" in column) == ("domain" in column):
            issues.append(
                SchemaIssue(
                    _pointer(base + [k]),
                    "exactly one of type or domain is required",
                )
            )
    return issues


def _semantic_issues(data):
    issues = []
    if not isinstance(data, dict):
        return issues
    for i, entity in _dicts(data.get("entities")):
        columns = entity.get("columns")
        issues.extend(_column_issues(columns, ["entities", i, "columns"]))
        if columns == [] and not entity.get("templates"):
            issues.append(
                SchemaIssue(
                    _pointer(["entities", i, "columns"]),
                    "columns must not be empty",
                )
            )
    for i, template in _dicts(data.get("templates")):
        issues.extend(
            _column_issues(template.get("columns"), ["templates", i, "columns"])
        )
    for i, source in _dicts(data.get("sources")):
        for j, table in _dicts(source.get("tables")):
            issues.extend(
                _column_issues(
                    table.get("columns"),
                    ["sources", i, "tables", j, "columns"],
                )
            )
    return issues


def validate(data):
    if data is None:
        return [SchemaIssue("", "file is empty")]
    validator = jsonschema.Draft202012Validator(json_schema())
    found = set()
    for error in validator.iter_errors(data):
        found.update(_issues_for_error(error))
    found.update(_semantic_issues(data))
    return sorted(found, key=lambda issue: (issue.pointer, issue.message))
