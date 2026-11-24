"""Structural validation of version-1 model files and the published JSON Schema."""

from dataclasses import dataclass

from jsonschema import Draft202012Validator

NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*$"
_IDENT = r"""['"][A-Za-z_][A-Za-z0-9_$]*['"]"""
REF_PATTERN = (
    r"^\s*(ref\(\s*" + _IDENT + r"\s*(,\s*" + _IDENT + r"\s*)?\)"
    r"|source\(\s*" + _IDENT + r"\s*,\s*" + _IDENT + r"\s*\))\s*$"
)

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
REFERENTIAL_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


def _ref(name):
    return {"$ref": "#/$defs/" + name}


def _closed(properties, required=()):
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
    }
    if required:
        schema["required"] = list(required)
    return schema


def _list_of(item, min_items=0):
    schema = {"type": "array", "items": item}
    if min_items:
        schema["minItems"] = min_items
    return schema


def _string():
    return {"type": "string"}


def _boolean():
    return {"type": "boolean"}


def _strings():
    return _list_of(_string())


def json_schema():
    defs = {
        "name": {"type": "string", "pattern": NAME_PATTERN, "maxLength": 128},
        "names": _list_of(_ref("name")),
        "ref": {"type": "string", "pattern": REF_PATTERN},
        "enforcement": {"enum": list(ENFORCEMENTS)},
        "classification": {"enum": list(CLASSIFICATIONS)},
        "referential_action": {"enum": list(REFERENTIAL_ACTIONS)},
        "accepted_values": _list_of({"type": ["string", "number", "boolean", "null"]}),
        "meta": {"type": "object"},
        "column": _closed(
            {
                "name": _ref("name"),
                "type": _string(),
                "domain": _ref("name"),
                "nullable": _boolean(),
                "default": _string(),
                "identity": _boolean(),
                "primary_key": _boolean(),
                "unique": _boolean(),
                "references": _ref("ref"),
                "description": _string(),
                "classification": _ref("classification"),
                "tags": _strings(),
                "accepted_values": _ref("accepted_values"),
                "meta": _ref("meta"),
                "renamed_from": _ref("name"),
            },
            required=["name"],
        ),
        "columns": _list_of(_ref("column")),
        "primary_key": {
            "if": {"type": "array"},
            "then": _ref("names"),
            "else": _closed(
                {
                    "columns": _ref("names"),
                    "enforcement": _ref("enforcement"),
                    "name": _ref("name"),
                },
                required=["columns"],
            ),
        },
        "unique_key": _closed(
            {
                "name": _ref("name"),
                "columns": _list_of(_ref("name"), min_items=1),
                "enforcement": _ref("enforcement"),
            },
            required=["columns"],
        ),
        "unique_keys": _list_of(_ref("unique_key")),
        "foreign_key": _closed(
            {
                "name": _ref("name"),
                "columns": _ref("names"),
                "references": _ref("ref"),
                "referenced_columns": _ref("names"),
                "on_delete": _ref("referential_action"),
                "on_update": _ref("referential_action"),
                "cardinality": {"enum": list(CARDINALITIES)},
                "optional": _boolean(),
                "enforcement": _ref("enforcement"),
            },
            required=["columns", "references"],
        ),
        "check": _closed(
            {
                "name": _ref("name"),
                "expression": _string(),
                "enforcement": _ref("enforcement"),
            },
            required=["expression"],
        ),
        "index": _closed(
            {
                "name": _ref("name"),
                "columns": _ref("names"),
                "unique": _boolean(),
            },
            required=["columns"],
        ),
        "grant": _closed(
            {
                "privilege": {"enum": list(PRIVILEGES)},
                "to": _list_of(_string(), min_items=1),
            },
            required=["privilege", "to"],
        ),
        "entity": _closed(
            {
                "name": _ref("name"),
                "schema": _ref("name"),
                "description": _string(),
                "subject_area": _string(),
                "tags": _strings(),
                "owner": _string(),
                "meta": _ref("meta"),
                "templates": _ref("names"),
                "columns": _ref("columns"),
                "primary_key": _ref("primary_key"),
                "unique_keys": _ref("unique_keys"),
                "foreign_keys": _list_of(_ref("foreign_key")),
                "checks": _list_of(_ref("check")),
                "indexes": _list_of(_ref("index")),
                "physical": {
                    "type": "object",
                    "additionalProperties": {"type": "object"},
                },
                "grants": _list_of(_ref("grant")),
                "renamed_from": _ref("name"),
                "enabled": _boolean(),
            },
            required=["name", "columns"],
        ),
        "domain": _closed(
            {
                "name": _ref("name"),
                "type": _string(),
                "nullable": _boolean(),
                "description": _string(),
                "classification": _ref("classification"),
                "tags": _strings(),
                "accepted_values": _ref("accepted_values"),
                "checks": _strings(),
            },
            required=["name", "type"],
        ),
        "template": _closed(
            {
                "name": _ref("name"),
                "columns": _list_of(_ref("column"), min_items=1),
            },
            required=["name", "columns"],
        ),
        "source_table": _closed(
            {
                "name": _ref("name"),
                "description": _string(),
                "columns": _ref("columns"),
                "primary_key": _ref("primary_key"),
                "unique_keys": _ref("unique_keys"),
            },
            required=["name"],
        ),
        "source": _closed(
            {
                "name": _ref("name"),
                "database": _string(),
                "schema": _string(),
                "description": _string(),
                "tables": _list_of(_ref("source_table")),
            },
            required=["name", "schema"],
        ),
    }
    schema = _closed(
        {
            "version": {"const": 1},
            "entities": _list_of(_ref("entity")),
            "domains": _list_of(_ref("domain")),
            "templates": _list_of(_ref("template")),
            "sources": _list_of(_ref("source")),
        },
        required=["version"],
    )
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://dmt.dev/schemas/model-file/v1.json",
        **schema,
        "$defs": defs,
    }


_TYPE_WORDS = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "null": "null",
    "array": "list",
    "object": "mapping",
}

_PATTERN_WORDS = {
    NAME_PATTERN: "invalid name",
    REF_PATTERN: "invalid reference",
}


def _pointer(parts):
    return "".join(
        "/" + str(part).replace("~", "~0").replace("/", "~1") for part in parts
    )


def _path(error):
    return list(error.absolute_path)


def _on_type(error):
    types = error.validator_value
    if isinstance(types, str):
        types = [types]
    words = " or ".join(_TYPE_WORDS[t] for t in types)
    return [SchemaIssue(_pointer(_path(error)), "must be a " + words)]


def _on_enum(error):
    values = ", ".join(str(v) for v in error.validator_value)
    return [SchemaIssue(_pointer(_path(error)), "must be one of " + values)]


def _on_const(error):
    return [SchemaIssue(_pointer(_path(error)), "version must be 1")]


def _on_pattern(error):
    word = _PATTERN_WORDS[error.validator_value]
    return [SchemaIssue(_pointer(_path(error)), f"{word} {error.instance}")]


def _on_max_length(error):
    return [SchemaIssue(_pointer(_path(error)), f"invalid name {error.instance}")]


def _on_min_items(error):
    path = _path(error)
    return [SchemaIssue(_pointer(path), f"{path[-1]} must not be empty")]


def _on_required(error):
    pointer = _pointer(_path(error))
    return [
        SchemaIssue(pointer, f"missing required key {key}")
        for key in error.validator_value
        if key not in error.instance
    ]


def _on_additional_properties(error):
    path = _path(error)
    known = error.schema["properties"]
    return [
        SchemaIssue(_pointer(path + [key]), f"unknown key {key}")
        for key in error.instance
        if key not in known
    ]


_HANDLERS = {
    "type": _on_type,
    "enum": _on_enum,
    "const": _on_const,
    "pattern": _on_pattern,
    "maxLength": _on_max_length,
    "minItems": _on_min_items,
    "required": _on_required,
    "additionalProperties": _on_additional_properties,
}


def _dicts(mapping, key):
    value = mapping.get(key)
    if not isinstance(value, list):
        return []
    return [(i, item) for i, item in enumerate(value) if isinstance(item, dict)]


def _extra_issues(data):
    issues = []
    if not isinstance(data, dict):
        return issues
    owners = [(["entities", i], e) for i, e in _dicts(data, "entities")]
    owners += [(["templates", i], t) for i, t in _dicts(data, "templates")]
    for i, source in _dicts(data, "sources"):
        owners += [
            (["sources", i, "tables", j], table)
            for j, table in _dicts(source, "tables")
        ]
    for path, owner in owners:
        for j, column in _dicts(owner, "columns"):
            if ("type" in column) == ("domain" in column):
                issues.append(
                    SchemaIssue(
                        _pointer(path + ["columns", j]),
                        "exactly one of type or domain is required",
                    )
                )
    for i, entity in _dicts(data, "entities"):
        if entity.get("columns") == [] and not entity.get("templates"):
            issues.append(
                SchemaIssue(
                    _pointer(["entities", i, "columns"]),
                    "columns must not be empty",
                )
            )
    return issues


def validate(data):
    if data is None:
        return [SchemaIssue("", "file is empty")]
    validator = Draft202012Validator(json_schema())
    issues = set()
    for error in validator.iter_errors(data):
        issues.update(_HANDLERS[error.validator](error))
    issues.update(_extra_issues(data))
    return sorted(issues, key=lambda issue: (issue.pointer, issue.message))
