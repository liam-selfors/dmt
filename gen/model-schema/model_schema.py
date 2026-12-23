"""Model schema: the version-1 model file structure, its validation and its JSON Schema."""

from __future__ import annotations

from dataclasses import dataclass

from jsonschema import Draft202012Validator

NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*$"
REF_PATTERN = (
    r"""^\s*(ref\(\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*(,\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*)?\)"""
    r"""|source\(\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*,\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*\))\s*$"""
)
PATH_PATTERN = r"^(/([A-Za-z0-9._~-]+|\{[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*\}))+$"
IMPORT_PATTERN = r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
CODE_PATTERN = r"^[a-z][a-z0-9_]*$"
SHAPE_PATTERN = r"^[A-Z][A-Za-z0-9]*$"
FIELD_PATTERN = r"^[A-Za-z][A-Za-z0-9_]*$"
SORT_PATTERN = r"^-?[A-Za-z_][A-Za-z0-9_$]*$"
COLUMN_REF_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$"

_PATTERN_PREFIX = {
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

_TYPE_NAMES = {
    "string": "string",
    "integer": "integer",
    "boolean": "boolean",
    "array": "list",
    "object": "mapping",
    "number": "number",
    "null": "null",
}

_PY_TYPES = {"string": str, "array": list, "object": dict}


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


# ---------------------------------------------------------------- builders


def _name():
    return {"type": "string", "pattern": NAME_PATTERN, "maxLength": 128}


def _string():
    return {"type": "string"}


def _boolean():
    return {"type": "boolean"}


def _pattern(pattern):
    return {"type": "string", "pattern": pattern}


def _enum(*values):
    return {"enum": list(values)}


def _list(items, non_empty=False):
    schema = {"type": "array", "items": items}
    if non_empty:
        schema["minItems"] = 1
    return schema


def _exactly_one(items):
    return {"type": "array", "items": items, "minItems": 1, "maxItems": 1}


def _object(properties, required=()):
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


def _mapping(keys, values):
    return {"type": "object", "propertyNames": keys, "additionalProperties": values}


def _classification():
    return _enum("public", "internal", "confidential", "restricted", "pii")


def _enforcement():
    return _enum("auto", "native", "informational", "test")


def _on_action():
    return _enum("no_action", "restrict", "cascade", "set_null", "set_default")


def _scalar():
    return {"type": ["string", "number", "boolean", "null"]}


def _column():
    return _object(
        {
            "name": _name(),
            "type": _string(),
            "domain": _name(),
            "nullable": _boolean(),
            "default": _string(),
            "identity": _boolean(),
            "primary_key": _boolean(),
            "unique": _boolean(),
            "references": _pattern(REF_PATTERN),
            "description": _string(),
            "classification": _classification(),
            "tags": _list(_string()),
            "accepted_values": _list(_scalar()),
            "meta": {"type": "object"},
            "renamed_from": _name(),
        },
        ["name"],
    )


def _primary_key():
    return {
        "anyOf": [
            _list(_name()),
            _object(
                {"columns": _list(_name()), "enforcement": _enforcement(), "name": _name()},
                ["columns"],
            ),
        ]
    }


def _unique_key():
    return _object(
        {"name": _name(), "columns": _list(_name(), True), "enforcement": _enforcement()},
        ["columns"],
    )


def _foreign_key():
    return _object(
        {
            "name": _name(),
            "columns": _list(_name()),
            "references": _pattern(REF_PATTERN),
            "referenced_columns": _list(_name()),
            "on_delete": _on_action(),
            "on_update": _on_action(),
            "cardinality": _enum("many_to_one", "one_to_one"),
            "optional": _boolean(),
            "enforcement": _enforcement(),
        },
        ["columns", "references"],
    )


def _check():
    return _object(
        {"name": _name(), "expression": _string(), "enforcement": _enforcement()},
        ["expression"],
    )


def _index():
    return _object(
        {"name": _name(), "columns": _list(_name()), "unique": _boolean()},
        ["columns"],
    )


def _grant():
    return _object(
        {
            "privilege": _enum("select", "insert", "update", "delete", "all"),
            "to": _list(_string(), True),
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
            "tags": _list(_string()),
            "owner": _string(),
            "meta": {"type": "object"},
            "templates": _list(_name()),
            "columns": _list(_column()),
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
    return _object(
        {
            "name": _name(),
            "type": _string(),
            "nullable": _boolean(),
            "description": _string(),
            "classification": _classification(),
            "tags": _list(_string()),
            "accepted_values": _list(_scalar()),
            "checks": _list(_string()),
        },
        ["name", "type"],
    )


def _template():
    return _object(
        {"name": _name(), "columns": _list(_column(), True)},
        ["name", "columns"],
    )


def _source():
    table = _object(
        {
            "name": _name(),
            "description": _string(),
            "columns": _list(_column()),
            "primary_key": _primary_key(),
            "unique_keys": _list(_unique_key()),
        },
        ["name"],
    )
    return _object(
        {
            "name": _name(),
            "database": _string(),
            "schema": _string(),
            "description": _string(),
            "tables": _list(table),
        },
        ["name", "schema"],
    )


def _field_type():
    return {"anyOf": [_string(), _exactly_one(_string())]}


def _field():
    return {
        "anyOf": [
            _string(),
            _exactly_one(_string()),
            _object(
                {
                    "type": _field_type(),
                    "column": _pattern(COLUMN_REF_PATTERN),
                    "nullable": _boolean(),
                    "required": _boolean(),
                    "accepted_values": _list({"type": ["string", "number", "boolean"]}, True),
                    "min": {"type": "number"},
                    "max": {"type": "number"},
                }
            ),
        ]
    }


def _operation(access, extra=None, required=()):
    properties = {"access": access, "guard": _pattern(IMPORT_PATTERN)}
    properties.update(extra or {})
    return _object(properties, required)


def _resource():
    access = lambda: _enum("public", "signed_in", "owner")  # noqa: E731
    operations = _object(
        {
            "list": _operation(
                access(),
                {
                    "filters": _list(_name()),
                    "sort": _list(_pattern(SORT_PATTERN)),
                    "page_size": {"type": "integer", "minimum": 1, "maximum": 200},
                },
            ),
            "get": _operation(access()),
            "create": _operation(
                access(),
                {"columns": _list(_name(), True), "conflict": _pattern(CODE_PATTERN)},
                ["columns"],
            ),
            "update": _operation(access(), {"columns": _list(_name(), True)}, ["columns"]),
            "delete": _operation(access()),
        }
    )
    operations["minProperties"] = 1
    return _object(
        {
            "entity": _pattern(REF_PATTERN),
            "path": _pattern(PATH_PATTERN),
            "key": {"anyOf": [_name(), _list(_name(), True)]},
            "columns": _list(_name(), True),
            "access": access(),
            "guard": _pattern(IMPORT_PATTERN),
            "owner": _name(),
            "operations": operations,
        },
        ["entity", "path", "operations"],
    )


def _route():
    return _object(
        {
            "name": _pattern(CODE_PATTERN),
            "method": _enum("get", "post", "put", "patch", "delete"),
            "path": _pattern(PATH_PATTERN),
            "handler": _pattern(IMPORT_PATTERN),
            "access": _enum("public", "signed_in"),
            "guard": _pattern(IMPORT_PATTERN),
            "lock": _pattern(REF_PATTERN),
            "body": _pattern(SHAPE_PATTERN),
            "query": _mapping(_pattern(FIELD_PATTERN), _field()),
            "response": {
                "anyOf": [_pattern(SHAPE_PATTERN), _exactly_one(_pattern(SHAPE_PATTERN))]
            },
            "status": {"type": "integer", "minimum": 200, "maximum": 299},
            "refusals": _mapping(
                _pattern(CODE_PATTERN), {"type": "integer", "minimum": 400, "maximum": 499}
            ),
        },
        ["name", "method", "path", "handler"],
    )


def _api():
    shape = _mapping(_pattern(FIELD_PATTERN), _field())
    shape["minProperties"] = 1
    return _object(
        {
            "title": _string(),
            "current_user": _object({"entity": _pattern(REF_PATTERN)}, ["entity"]),
            "not_found": _mapping(_name(), _pattern(CODE_PATTERN)),
            "max_body_bytes": {"type": "integer", "minimum": 1},
            "resources": _list(_resource()),
            "routes": _list(_route()),
            "shapes": _mapping(_pattern(SHAPE_PATTERN), shape),
        }
    )


def json_schema() -> dict:
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://dmt.dev/schemas/model-file/v1.json",
    }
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


# ---------------------------------------------------------------- validation


def _pointer(parts):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def _issue(parts, message):
    return SchemaIssue(_pointer(parts), message)


def _type_message(types):
    if isinstance(types, str):
        types = [types]
    names = ["a " + _TYPE_NAMES[t] for t in types]
    if len(names) == 1:
        return "must be " + names[0]
    return "must be " + ", ".join(names[:-1]) + " or " + names[-1]


def _pattern_message(err, schema_path):
    prefix = _PATTERN_PREFIX[err.validator_value]
    if err.validator_value == CODE_PATTERN and schema_path[-2] == "name":
        prefix = "invalid name"
    return f"{prefix} {err.instance}"


def _range_message(err, schema_path):
    low = err.schema["minimum"]
    if "maximum" in err.schema:
        return f"must be between {low} and {err.schema['maximum']}"
    return f"must be at least {low}"


def _items_message(err, schema_path):
    if err.schema.get("maxItems") == 1:
        return "must have exactly one item"
    return "must not be empty"


_MESSAGES = {
    "type": lambda err, sp: _type_message(err.validator_value),
    "enum": lambda err, sp: "must be one of " + ", ".join(str(v) for v in err.validator_value),
    "const": lambda err, sp: "version must be 1",
    "pattern": _pattern_message,
    "maxLength": lambda err, sp: f"invalid name {err.instance}",
    "minItems": _items_message,
    "maxItems": _items_message,
    "minProperties": lambda err, sp: "must not be empty",
    "minimum": _range_message,
    "maximum": _range_message,
}


def _collect(err, out):
    path = list(err.absolute_path)
    kind = err.validator
    if kind == "anyOf":
        branches = err.validator_value
        for index, branch in enumerate(branches):
            if isinstance(err.instance, _PY_TYPES[branch["type"]]):
                for sub in err.context:
                    if sub.relative_schema_path[0] == index:
                        _collect(sub, out)
                return
        out.add(_issue(path, _type_message([b["type"] for b in branches])))
        return
    if kind == "additionalProperties":
        known = err.schema["properties"]
        for key in err.instance:
            if key not in known:
                out.add(_issue(path + [key], f"unknown key {key}"))
        return
    if kind == "required":
        for key in err.validator_value:
            if key not in err.instance:
                out.add(_issue(path, f"missing required key {key}"))
        return
    schema_path = list(err.absolute_schema_path)
    if schema_path[-2:-1] == ["propertyNames"]:
        path.append(err.instance)
    out.add(_issue(path, _MESSAGES[kind](err, schema_path)))


def _items(value):
    return enumerate(value) if isinstance(value, list) else ()


def _check_columns(columns, base, out):
    for j, column in _items(columns):
        if isinstance(column, dict) and ("type" in column) == ("domain" in column):
            out.add(_issue(base + [j], "exactly one of type or domain is required"))


def _check_fields(fields, base, out):
    if isinstance(fields, dict):
        for name, field in fields.items():
            if isinstance(field, dict) and ("type" in field) == ("column" in field):
                out.add(_issue(base + [name], "exactly one of type or column is required"))


def _structure(data, out):
    if not isinstance(data, dict):
        return
    for i, entity in _items(data.get("entities")):
        if isinstance(entity, dict):
            columns = entity.get("columns")
            _check_columns(columns, ["entities", i, "columns"], out)
            if isinstance(columns, list) and not columns and not entity.get("templates"):
                out.add(_issue(["entities", i, "columns"], "columns must not be empty"))
    for i, template in _items(data.get("templates")):
        if isinstance(template, dict):
            _check_columns(template.get("columns"), ["templates", i, "columns"], out)
    for i, source in _items(data.get("sources")):
        if isinstance(source, dict):
            for j, table in _items(source.get("tables")):
                if isinstance(table, dict):
                    _check_columns(
                        table.get("columns"), ["sources", i, "tables", j, "columns"], out
                    )
    api = data.get("api")
    if isinstance(api, dict):
        shapes = api.get("shapes")
        if isinstance(shapes, dict):
            for shape_name, fields in shapes.items():
                _check_fields(fields, ["api", "shapes", shape_name], out)
        for k, route in _items(api.get("routes")):
            if isinstance(route, dict):
                _check_fields(route.get("query"), ["api", "routes", k, "query"], out)


def validate(data) -> list:
    if data is None:
        return [SchemaIssue("", "file is empty")]
    out = set()
    for err in Draft202012Validator(json_schema()).iter_errors(data):
        _collect(err, out)
    _structure(data, out)
    return sorted(out, key=lambda issue: (issue.pointer, issue.message))
