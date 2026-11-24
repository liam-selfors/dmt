"""Structural validation of version-1 dmt model files.

`json_schema()` publishes the version-1 model file format as a JSON Schema
(Draft 2020-12); `validate(data)` checks one parsed model file against it,
plus the column / entity shape rules that a plain schema does not express,
and reports every violation as a `SchemaIssue`.
"""

from dataclasses import dataclass

from jsonschema import Draft202012Validator

NAME_PATTERN = r"^[A-Za-z_][A-Za-z0-9_$]*$"
REF_PATTERN = (
    r"""^\s*(ref\(\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*"""
    r"""(,\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*)?\)"""
    r"""|source\(\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*,"""
    r"""\s*['"][A-Za-z_][A-Za-z0-9_$]*['"]\s*\))\s*$"""
)

CLASSIFICATIONS = ["public", "internal", "confidential", "restricted", "pii"]
REFERENTIAL_ACTIONS = ["no_action", "restrict", "cascade", "set_null", "set_default"]
CARDINALITIES = ["many_to_one", "one_to_one"]
ENFORCEMENTS = ["auto", "native", "informational", "test"]
PRIVILEGES = ["select", "insert", "update", "delete", "all"]

TYPE_OR_DOMAIN = "exactly one of type or domain is required"
COLUMNS_NOT_EMPTY = "columns must not be empty"

_TYPE_NAMES = {
    "string": "string",
    "integer": "integer",
    "number": "number",
    "boolean": "boolean",
    "array": "list",
    "object": "mapping",
    "null": "null",
}


@dataclass(frozen=True)
class SchemaIssue:
    pointer: str
    message: str


def _ref(name):
    return {"$ref": "#/$defs/" + name}


def _list_of(item, non_empty=False):
    schema = {"type": "array", "items": item}
    if non_empty:
        schema["minItems"] = 1
    return schema


def _object(properties, required=()):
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
    name = _ref("name")
    names = _list_of(_ref("name"))
    strings = _list_of({"type": "string"})
    enforcement = _ref("enforcement")

    column = _object(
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
            "classification": {"enum": list(CLASSIFICATIONS)},
            "tags": strings,
            "accepted_values": _list_of(
                {"type": ["string", "number", "boolean", "null"]}
            ),
            "meta": mapping,
            "renamed_from": name,
        },
        required=["name"],
    )

    primary_key = {
        "type": ["array", "object"],
        "items": _ref("name"),
        "properties": {
            "columns": names,
            "enforcement": enforcement,
            "name": name,
        },
        "required": ["columns"],
        "additionalProperties": False,
    }

    unique_key = _object(
        {
            "name": name,
            "columns": _list_of(_ref("name"), non_empty=True),
            "enforcement": enforcement,
        },
        required=["columns"],
    )

    foreign_key = _object(
        {
            "name": name,
            "columns": names,
            "references": _ref("ref"),
            "referenced_columns": names,
            "on_delete": {"enum": list(REFERENTIAL_ACTIONS)},
            "on_update": {"enum": list(REFERENTIAL_ACTIONS)},
            "cardinality": {"enum": list(CARDINALITIES)},
            "optional": boolean,
            "enforcement": enforcement,
        },
        required=["columns", "references"],
    )

    check = _object(
        {"name": name, "expression": string, "enforcement": enforcement},
        required=["expression"],
    )

    index = _object(
        {"name": name, "columns": names, "unique": boolean},
        required=["columns"],
    )

    grant = _object(
        {
            "privilege": {"enum": list(PRIVILEGES)},
            "to": _list_of({"type": "string"}, non_empty=True),
        },
        required=["privilege", "to"],
    )

    domain = _object(
        {
            "name": name,
            "type": string,
            "nullable": boolean,
            "description": string,
            "classification": {"enum": list(CLASSIFICATIONS)},
            "tags": strings,
            "accepted_values": _list_of(
                {"type": ["string", "number", "boolean", "null"]}
            ),
            "checks": strings,
        },
        required=["name", "type"],
    )

    template = _object(
        {"name": name, "columns": _list_of(_ref("column"), non_empty=True)},
        required=["name", "columns"],
    )

    entity = _object(
        {
            "name": name,
            "schema": name,
            "description": string,
            "subject_area": string,
            "tags": strings,
            "owner": string,
            "meta": mapping,
            "templates": names,
            "columns": _list_of(_ref("column")),
            "primary_key": _ref("primary_key"),
            "unique_keys": _list_of(_ref("unique_key")),
            "foreign_keys": _list_of(_ref("foreign_key")),
            "checks": _list_of(_ref("check")),
            "indexes": _list_of(_ref("index")),
            "physical": {"type": "object", "additionalProperties": mapping},
            "grants": _list_of(_ref("grant")),
            "renamed_from": name,
            "enabled": boolean,
        },
        required=["name", "columns"],
    )

    source_table = _object(
        {
            "name": name,
            "description": string,
            "columns": _list_of(_ref("column")),
            "primary_key": _ref("primary_key"),
            "unique_keys": _list_of(_ref("unique_key")),
        },
        required=["name"],
    )

    source = _object(
        {
            "name": name,
            "database": string,
            "schema": string,
            "description": string,
            "tables": _list_of(_ref("source_table")),
        },
        required=["name", "schema"],
    )

    schema = _object(
        {
            "version": {"const": 1},
            "entities": _list_of(_ref("entity")),
            "domains": _list_of(_ref("domain")),
            "templates": _list_of(_ref("template")),
            "sources": _list_of(_ref("source")),
        },
        required=["version"],
    )
    result = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://dmt.dev/schemas/model-file/v1.json",
        "title": "dmt model file (format version 1)",
    }
    result.update(schema)
    result["$defs"] = {
        "name": {"type": "string", "pattern": NAME_PATTERN, "maxLength": 128},
        "ref": {"type": "string", "pattern": REF_PATTERN},
        "enforcement": {"enum": list(ENFORCEMENTS)},
        "column": column,
        "primary_key": primary_key,
        "unique_key": unique_key,
        "foreign_key": foreign_key,
        "check": check,
        "index": index,
        "grant": grant,
        "domain": domain,
        "template": template,
        "entity": entity,
        "source_table": source_table,
        "source": source,
    }
    return result


def _escape(token):
    return str(token).replace("~", "~0").replace("/", "~1")


def _pointer(path):
    return "".join("/" + _escape(token) for token in path)


def _issues_for(error):
    path = list(error.absolute_path)
    pointer = _pointer(path)
    validator = error.validator
    if validator == "additionalProperties":
        known = error.schema.get("properties", {})
        return [
            SchemaIssue(_pointer(path + [key]), "unknown key %s" % key)
            for key in error.instance
            if key not in known
        ]
    if validator == "required":
        return [
            SchemaIssue(pointer, "missing required key %s" % key)
            for key in error.validator_value
            if key not in error.instance
        ]
    if validator == "type":
        expected = error.validator_value
        if isinstance(expected, str):
            expected = [expected]
        text = " or ".join(_TYPE_NAMES[t] for t in expected)
        return [SchemaIssue(pointer, "must be a %s" % text)]
    if validator == "enum":
        values = ", ".join(str(v) for v in error.validator_value)
        return [SchemaIssue(pointer, "must be one of %s" % values)]
    if validator == "const":
        return [SchemaIssue(pointer, "version must be 1")]
    if validator == "pattern":
        if error.schema.get("pattern") == NAME_PATTERN:
            return [SchemaIssue(pointer, "invalid name %s" % error.instance)]
        return [SchemaIssue(pointer, "invalid reference %s" % error.instance)]
    if validator == "maxLength":
        return [SchemaIssue(pointer, "invalid name %s" % error.instance)]
    # minItems
    return [SchemaIssue(pointer, "must not be empty")]


def _dicts(value, pointer):
    if isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, dict):
                yield item, "%s/%d" % (pointer, index)


def _column_issues(owner, pointer):
    for column, column_pointer in _dicts(owner.get("columns"), pointer + "/columns"):
        if ("type" in column) == ("domain" in column):
            yield SchemaIssue(column_pointer, TYPE_OR_DOMAIN)


def _shape_issues(data):
    issues = []
    if not isinstance(data, dict):
        return issues
    for entity, pointer in _dicts(data.get("entities"), "/entities"):
        issues.extend(_column_issues(entity, pointer))
        columns = entity.get("columns")
        if isinstance(columns, list) and not columns and not entity.get("templates"):
            issues.append(SchemaIssue(pointer + "/columns", COLUMNS_NOT_EMPTY))
    for template, pointer in _dicts(data.get("templates"), "/templates"):
        issues.extend(_column_issues(template, pointer))
    for source, source_pointer in _dicts(data.get("sources"), "/sources"):
        for table, pointer in _dicts(source.get("tables"), source_pointer + "/tables"):
            issues.extend(_column_issues(table, pointer))
    return issues


def validate(data):
    if data is None:
        return [SchemaIssue("", "file is empty")]
    issues = set()
    validator = Draft202012Validator(json_schema())
    for error in validator.iter_errors(data):
        issues.update(_issues_for(error))
    issues.update(_shape_issues(data))
    return sorted(issues, key=lambda issue: (issue.pointer, issue.message))
