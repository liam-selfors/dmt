"""dbt exporter: renders a dmt manifest as dbt sources, contracts and staging models."""

import re

import yaml


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _dump(data):
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def _entities(manifest):
    nodes = _get(manifest, "nodes", {}) or {}
    return nodes, [n for n in nodes.values() if _get(n, "resource_type") == "entity"]


def _key_columns(key):
    return list(_get(key, "columns", []) or [])


def _keys(node):
    keys = []
    pk = _get(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_get(node, "unique_keys", []) or [])
    return keys


def _column_tests(node, column, nodes):
    name = _get(column, "name")
    tests = []
    if not _get(column, "nullable", True):
        tests.append("not_null")
    if any(_key_columns(k) == [name] for k in _keys(node)):
        tests.append("unique")
    for fk in _get(node, "foreign_keys", []) or []:
        cols = list(_get(fk, "columns", []) or [])
        if cols != [name]:
            continue
        target = nodes.get(_get(fk, "ref_unique_id"))
        if target is None or _get(target, "resource_type") != "entity":
            continue
        ref_cols = list(_get(fk, "referenced_columns", []) or [])
        tests.append({
            "relationships": {
                "arguments": {
                    "to": "source('%s', '%s')" % (_get(target, "schema"), _get(target, "name")),
                    "field": ref_cols[0],
                }
            }
        })
    values = _get(column, "accepted_values")
    if values is not None:
        tests.append({"accepted_values": {"arguments": {"values": list(values)}}})
    return tests


def _table_tests(node, dbt_utils):
    tests = []
    if dbt_utils:
        for key in _keys(node):
            cols = _key_columns(key)
            if len(cols) > 1:
                tests.append({
                    "dbt_utils.unique_combination_of_columns": {
                        "arguments": {"combination_of_columns": cols}
                    }
                })
    return tests


def _source_table(node, dialect, nodes, dbt_utils):
    table = {"name": _get(node, "name")}
    description = _get(node, "description", "")
    if description:
        table["description"] = description
    tags = list(_get(node, "tags", []) or [])
    if tags:
        table["tags"] = tags
    dmt = {"unique_id": _get(node, "unique_id")}
    owner = _get(node, "owner")
    if owner is not None:
        dmt["owner"] = owner
    subject_area = _get(node, "subject_area")
    if subject_area is not None:
        dmt["subject_area"] = subject_area
    table["meta"] = {"dmt": dmt}
    table_tests = _table_tests(node, dbt_utils)
    if table_tests:
        table["data_tests"] = table_tests
    columns = []
    for column in _get(node, "columns", []) or []:
        entry = {"name": _get(column, "name")}
        col_description = _get(column, "description", "")
        if col_description:
            entry["description"] = col_description
        entry["data_type"] = dialect.render_type(_get(column, "type"))
        classification = _get(column, "classification")
        if classification is not None:
            entry["meta"] = {"dmt": {"classification": classification}}
        col_tests = _column_tests(node, column, nodes)
        if col_tests:
            entry["data_tests"] = col_tests
        columns.append(entry)
    table["columns"] = columns
    return table


def _check_columns(expression, column_names):
    tokens = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expression or ""))
    return [c for c in column_names if c in tokens]


def _contract_model(node, dialect):
    columns = list(_get(node, "columns", []) or [])
    names = [_get(c, "name") for c in columns]
    pk = _get(node, "primary_key")
    pk_cols = _key_columns(pk) if pk is not None else []
    checks = list(_get(node, "checks", []) or [])
    out_columns = []
    for column in columns:
        name = _get(column, "name")
        constraints = []
        if not _get(column, "nullable", True):
            constraints.append({"type": "not_null"})
        if pk_cols == [name]:
            constraints.append({"type": "primary_key"})
        for check in checks:
            expression = _get(check, "expression")
            if _check_columns(expression, names) == [name]:
                constraints.append({"type": "check", "expression": expression})
        out_columns.append({
            "name": name,
            "data_type": dialect.render_type(_get(column, "type")),
            "constraints": constraints,
        })
    return {
        "name": "stg_%s" % _get(node, "name"),
        "config": {"contract": {"enforced": True}, "materialized": "view"},
        "columns": out_columns,
    }


def _staging_sql(node):
    names = [_get(c, "name") for c in _get(node, "columns", []) or []]
    return "select\n    %s\nfrom {{ source('%s', '%s') }}\n" % (
        ",\n    ".join(names), _get(node, "schema"), _get(node, "name"))


def export(manifest, dialect, *, contracts=False, dbt_utils=True, repo_root=None):
    nodes, entities = _entities(manifest)
    by_schema = {}
    for node in entities:
        by_schema.setdefault(_get(node, "schema"), []).append(node)
    files = {}
    for schema in sorted(by_schema):
        members = by_schema[schema]
        source = {"name": schema, "schema": schema}
        database = next((_get(n, "database") for n in members
                         if _get(n, "database") is not None), None)
        if database is not None:
            source["database"] = database
        source["tables"] = [_source_table(n, dialect, nodes, dbt_utils) for n in members]
        files["sources/%s.yml" % schema] = _dump({"version": 2, "sources": [source]})
        if contracts:
            files["models/%s/_contracts.yml" % schema] = _dump({
                "version": 2,
                "models": [_contract_model(n, dialect) for n in members],
            })
            for node in members:
                files["models/%s/stg_%s.sql" % (schema, _get(node, "name"))] = _staging_sql(node)
    return files
