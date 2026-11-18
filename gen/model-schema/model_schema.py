"""Model schema: structural validation of version-1 dmt model files."""

from dataclasses import dataclass

import jsonschema

NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*$"
REF_PATTERN = (
    r"^\s*(ref\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*"
    r"(,\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*)?\)"
    r"|source\(\s*['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*,\s*"
    r"['\"][A-Za-z_][A-Za-z0-9_$]*['\"]\s*\))\s*$"
)

_TYPE_NAMES = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "null": "null",
    "array": "list",
    "object": "mapping",
}

_COLUMN_TYPE_OR_DOMAIN = "exactly one of type or domain is required"
_COLUMNS_EMPTY = "columns must not be empty"


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


def _ref(name):
    return {"$ref": "#/$defs/" + name}


def _list_of(item, min_items=None):
    schema = {"type": "array", "items": item}
    if min_items is not None:
        schema["minItems"] = min_items
    return schema


def _obj(properties, required=()):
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
    name = _ref("name")
    names = _list_of(name)
    strings = _list_of(string)
    enforcement = _ref("enforcement")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://dmt.dev/schemas/model-file/v1.json",
        "$defs": {
            "name": {"type": "string", "pattern": NAME_PATTERN, "maxLength": 128},
            "ref": {"type": "string", "pattern": REF_PATTERN},
            "enforcement": {"enum": ["auto", "native", "informational", "test"]},
            "classification": {
                "enum": ["public", "internal", "confidential", "restricted", "pii"]
            },
            "action": {
                "enum": ["no_action", "restrict", "cascade", "set_null", "set_default"]
            },
            "meta": {"type": "object"},
            "scalars": _list_of({"type": ["string", "number", "boolean", "null"]}),
            "primaryKey": {
                "type": ["array", "object"],
                "items": name,
                "properties": {
                    "columns": names,
                    "enforcement": enforcement,
                    "name": name,
                },
                "required": ["columns"],
                "additionalProperties": False,
            },
            "column": _obj(
                {
                    "name": name,
                    "type": string,
                    "domain": name,
                    "nullable": boolean,
                    "default": string,
                    "identity": boolean,
                    "primary_key": boolean,
                    "unique": boolean,
                    "references": _ref("ref"),
                    "description": string,
                    "classification": _ref("classification"),
                    "tags": strings,
                    "accepted_values": _ref("scalars"),
                    "meta": _ref("meta"),
                    "renamed_from": name,
                },
                ["name"],
            ),
            "uniqueKey": _obj(
                {
                    "name": name,
                    "columns": _list_of(name, 1),
                    "enforcement": enforcement,
                },
                ["columns"],
            ),
            "foreignKey": _obj(
                {
                    "name": name,
                    "columns": names,
                    "references": _ref("ref"),
                    "referenced_columns": names,
                    "on_delete": _ref("action"),
                    "on_update": _ref("action"),
                    "cardinality": {"enum": ["many_to_one", "one_to_one"]},
                    "optional": boolean,
                    "enforcement": enforcement,
                },
                ["columns", "references"],
            ),
            "check": _obj(
                {"name": name, "expression": string, "enforcement": enforcement},
                ["expression"],
            ),
            "index": _obj(
                {"name": name, "columns": names, "unique": boolean},
                ["columns"],
            ),
            "grant": _obj(
                {
                    "privilege": {
                        "enum": ["select", "insert", "update", "delete", "all"]
                    },
                    "to": _list_of(string, 1),
                },
                ["privilege", "to"],
            ),
            "entity": _obj(
                {
                    "name": name,
                    "schema": name,
                    "description": string,
                    "subject_area": string,
                    "tags": strings,
                    "owner": string,
                    "meta": _ref("meta"),
                    "templates": names,
                    "columns": _list_of(_ref("column")),
                    "primary_key": _ref("primaryKey"),
                    "unique_keys": _list_of(_ref("uniqueKey")),
                    "foreign_keys": _list_of(_ref("foreignKey")),
                    "checks": _list_of(_ref("check")),
                    "indexes": _list_of(_ref("index")),
                    "physical": {
                        "type": "object",
                        "additionalProperties": {"type": "object"},
                    },
                    "grants": _list_of(_ref("grant")),
                    "renamed_from": name,
                    "enabled": boolean,
                },
                ["name", "columns"],
            ),
            "domain": _obj(
                {
                    "name": name,
                    "type": string,
                    "nullable": boolean,
                    "description": string,
                    "classification": _ref("classification"),
                    "tags": strings,
                    "accepted_values": _ref("scalars"),
                    "checks": strings,
                },
                ["name", "type"],
            ),
            "template": _obj(
                {"name": name, "columns": _list_of(_ref("column"), 1)},
                ["name", "columns"],
            ),
            "sourceTable": _obj(
                {
                    "name": name,
                    "description": string,
                    "columns": _list_of(_ref("column")),
                    "primary_key": _ref("primaryKey"),
                    "unique_keys": _list_of(_ref("uniqueKey")),
                },
                ["name"],
            ),
            "source": _obj(
                {
                    "name": name,
                    "database": string,
                    "schema": string,
                    "description": string,
                    "tables": _list_of(_ref("sourceTable")),
                },
                ["name", "schema"],
            ),
        },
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
    }


def _pointer(parts):
    return "".join(
        "/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts
    )


def _type_message(error):
    expected = error.validator_value
    types = [expected] if isinstance(expected, str) else expected
    return "must be a " + " or ".join(_TYPE_NAMES[t] for t in types)


def _pattern_message(error):
    if error.validator_value == REF_PATTERN:
        return "invalid reference " + str(error.instance)
    return "invalid name " + str(error.instance)


_MESSAGES = {
    "type": _type_message,
    "enum": lambda e: "must be one of " + ", ".join(str(v) for v in e.validator_value),
    "pattern": _pattern_message,
    "maxLength": lambda e: "invalid name " + str(e.instance),
    "const": lambda e: "version must be 1",
    "minItems": lambda e: str(e.path[-1]) + " must not be empty",
}


def _issues(error):
    path = list(error.path)
    if error.validator == "additionalProperties":
        known = error.schema.get("properties", {})
        return [
            (_pointer(path + [k]), "unknown key " + str(k))
            for k in error.instance
            if k not in known
        ]
    if error.validator == "required":
        return [
            (_pointer(path), "missing required key " + k)
            for k in error.validator_value
            if k not in error.instance
        ]
    return [(_pointer(path), _MESSAGES[error.validator](error))]


def _dicts(container, key):
    value = container.get(key)
    if not isinstance(value, list):
        return []
    return [(i, item) for i, item in enumerate(value) if isinstance(item, dict)]


def _column_issues(owner, base):
    return [
        (base + "/columns/" + str(i), _COLUMN_TYPE_OR_DOMAIN)
        for i, column in _dicts(owner, "columns")
        if ("type" in column) == ("domain" in column)
    ]


def _semantic(data):
    out = []
    for ei, entity in _dicts(data, "entities"):
        base = "/entities/" + str(ei)
        if entity.get("columns") == [] and not entity.get("templates"):
            out.append((base + "/columns", _COLUMNS_EMPTY))
        out.extend(_column_issues(entity, base))
    for ti, template in _dicts(data, "templates"):
        out.extend(_column_issues(template, "/templates/" + str(ti)))
    for si, source in _dicts(data, "sources"):
        for ti, table in _dicts(source, "tables"):
            out.extend(
                _column_issues(table, "/sources/" + str(si) + "/tables/" + str(ti))
            )
    return out


def validate(data):
    if data is None:
        return [SchemaIssue("", "file is empty")]
    found = set()
    validator = jsonschema.Draft202012Validator(json_schema())
    for error in validator.iter_errors(data):
        found.update(_issues(error))
    if isinstance(data, dict):
        found.update(_semantic(data))
    return [SchemaIssue(pointer, message) for pointer, message in sorted(found)]
