"""Export a dmt manifest as dbt project files."""

import re

import yaml

_JINJA_OPEN = re.compile(r"\{[{%#]")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


class _Dumper(yaml.SafeDumper):
    pass


def _represent_str(dumper, value):
    if _JINJA_OPEN.search(value):
        return dumper.represent_scalar("tag:yaml.org,2002:str", value, style='"')
    return dumper.represent_str(value)


_Dumper.add_representer(str, _represent_str)


def _escape(text):
    return _JINJA_OPEN.sub(lambda m: "{{ '" + m.group(0) + "' }}", text)


def _dump(data):
    return _escape(yaml.dump(data, Dumper=_Dumper, sort_keys=False))


def _single_key_columns(node):
    singles = set()
    keys = []
    pk = _g(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_g(node, "unique_keys") or [])
    for key in keys:
        cols = list(_g(key, "columns") or [])
        if len(cols) == 1:
            singles.add(cols[0])
    return singles


def _column_tests(node, column, nodes, singles):
    name = _g(column, "name")
    tests = []
    if _g(column, "nullable", True) is False:
        tests.append("not_null")
    if name in singles:
        tests.append("unique")
    for fk in _g(node, "foreign_keys") or []:
        cols = list(_g(fk, "columns") or [])
        if cols != [name]:
            continue
        target = nodes.get(_g(fk, "ref_unique_id"))
        if target is None or _g(target, "resource_type") != "entity":
            continue
        ref_cols = list(_g(fk, "referenced_columns") or [])
        tests.append({"relationships": {"arguments": {
            "to": "source('%s', '%s')" % (_g(target, "schema"), _g(target, "name")),
            "field": ref_cols[0],
        }}})
    accepted = _g(column, "accepted_values")
    if accepted is not None:
        tests.append({"accepted_values": {"arguments": {"values": list(accepted)}}})
    return tests


def _table_tests(node, dbt_utils):
    tests = []
    if not dbt_utils:
        return tests
    keys = []
    pk = _g(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_g(node, "unique_keys") or [])
    for key in keys:
        cols = list(_g(key, "columns") or [])
        if len(cols) > 1:
            tests.append({"dbt_utils.unique_combination_of_columns": {
                "arguments": {"combination_of_columns": cols}}})
    return tests


def _table_entry(node, dialect, nodes, dbt_utils):
    entry = {"name": _g(node, "name")}
    description = _g(node, "description")
    if description:
        entry["description"] = description
    tags = list(_g(node, "tags") or [])
    if tags:
        entry["tags"] = tags
    dmt = {"unique_id": _g(node, "unique_id")}
    owner = _g(node, "owner")
    if owner is not None:
        dmt["owner"] = owner
    subject_area = _g(node, "subject_area")
    if subject_area is not None:
        dmt["subject_area"] = subject_area
    entry["meta"] = {"dmt": dmt}
    table_tests = _table_tests(node, dbt_utils)
    if table_tests:
        entry["data_tests"] = table_tests
    singles = _single_key_columns(node)
    columns = []
    for column in _g(node, "columns") or []:
        col = {"name": _g(column, "name")}
        col_description = _g(column, "description")
        if col_description:
            col["description"] = col_description
        col["data_type"] = dialect.render_type(_g(column, "type"))
        classification = _g(column, "classification")
        if classification is not None:
            col["meta"] = {"dmt": {"classification": classification}}
        col_tests = _column_tests(node, column, nodes, singles)
        if col_tests:
            col["data_tests"] = col_tests
        columns.append(col)
    entry["columns"] = columns
    return entry


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_STRING = re.compile(r"'(?:[^']|'')*'")


def _check_columns(expression, column_names):
    stripped = _STRING.sub(" ", expression)
    return {tok for tok in _IDENT.findall(stripped) if tok in column_names}


def _contract_entry(node, dialect):
    columns = list(_g(node, "columns") or [])
    names = {_g(c, "name") for c in columns}
    pk = _g(node, "primary_key")
    pk_cols = list(_g(pk, "columns") or []) if pk is not None else []
    out = []
    for column in columns:
        name = _g(column, "name")
        constraints = []
        if _g(column, "nullable", True) is False:
            constraints.append({"type": "not_null", "warn_unsupported": False})
        if pk_cols == [name]:
            constraints.append({"type": "primary_key", "warn_unsupported": False})
        for check in _g(node, "checks") or []:
            expression = _g(check, "expression")
            if _check_columns(expression, names) == {name}:
                constraints.append({"type": "check", "expression": expression,
                                    "warn_unsupported": False})
        out.append({"name": name,
                    "data_type": dialect.render_type(_g(column, "type")),
                    "constraints": constraints})
    return {"name": "stg_%s" % _g(node, "name"),
            "config": {"contract": {"enforced": True}, "materialized": "view"},
            "columns": out}


def _staging_sql(node):
    cols = [_g(c, "name") for c in _g(node, "columns") or []]
    body = ",\n".join("    %s" % c for c in cols)
    return "select\n%s\nfrom {{ source('%s', '%s') }}\n" % (
        body, _g(node, "schema"), _g(node, "name"))


def export(manifest, dialect, *, contracts=False, dbt_utils=True, repo_root=None):
    nodes = dict(_g(manifest, "nodes") or {})
    by_schema = {}
    for node in nodes.values():
        if _g(node, "resource_type") == "entity":
            by_schema.setdefault(_g(node, "schema"), []).append(node)
    files = {}
    for schema in sorted(by_schema):
        entities = by_schema[schema]
        source = {"name": schema, "schema": schema}
        database = _g(entities[0], "database")
        if database is not None:
            source["database"] = database
        source["tables"] = [_table_entry(n, dialect, nodes, dbt_utils) for n in entities]
        files["sources/%s.yml" % schema] = _dump({"version": 2, "sources": [source]})
        if contracts:
            files["models/%s/_contracts.yml" % schema] = _dump(
                {"version": 2, "models": [_contract_entry(n, dialect) for n in entities]})
            for n in entities:
                files["models/%s/stg_%s.sql" % (schema, _g(n, "name"))] = _staging_sql(n)
    return files
