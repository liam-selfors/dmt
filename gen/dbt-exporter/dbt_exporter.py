"""dbt Exporter: renders a dmt manifest as dbt sources, contracts and staging models."""

import re

import yaml


def _g(obj, key, default=None):
    """Read ``key`` from a dict or an object attribute."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _dump(data):
    return yaml.safe_dump(data, sort_keys=False, default_flow_style=False)


def _entities(manifest):
    nodes = _g(manifest, "nodes", {}) or {}
    return [n for n in nodes.values() if _g(n, "resource_type") == "entity"]


def _key_columns(key):
    return list(_g(key, "columns", []) or [])


def _node_keys(node):
    keys = []
    pk = _g(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_g(node, "unique_keys", []) or [])
    return keys


def _column_tests(node, column, nodes):
    name = _g(column, "name")
    tests = []
    if not _g(column, "nullable", True):
        tests.append("not_null")
    if any(_key_columns(k) == [name] for k in _node_keys(node)):
        tests.append("unique")
    for fk in _g(node, "foreign_keys", []) or []:
        cols = list(_g(fk, "columns", []) or [])
        if cols != [name]:
            continue
        target = nodes.get(_g(fk, "ref_unique_id"))
        if target is None or _g(target, "resource_type") != "entity":
            continue
        ref_cols = list(_g(fk, "referenced_columns", []) or [])
        tests.append({"relationships": {"arguments": {
            "to": "source('%s', '%s')" % (_g(target, "schema"), _g(target, "name")),
            "field": ref_cols[0],
        }}})
    values = _g(column, "accepted_values")
    if values:
        tests.append({"accepted_values": {"arguments": {"values": list(values)}}})
    return tests


def _table_tests(node, dbt_utils):
    tests = []
    if not dbt_utils:
        return tests
    for key in _node_keys(node):
        cols = _key_columns(key)
        if len(cols) > 1:
            tests.append({"dbt_utils.unique_combination_of_columns": {
                "arguments": {"combination_of_columns": cols}}})
    return tests


def _table_entry(node, dialect, nodes, dbt_utils):
    entry = {"name": _g(node, "name")}
    description = _g(node, "description", "")
    if description:
        entry["description"] = description
    tags = list(_g(node, "tags", []) or [])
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
    columns = []
    for column in _g(node, "columns", []) or []:
        col = {"name": _g(column, "name")}
        col_description = _g(column, "description", "")
        if col_description:
            col["description"] = col_description
        col["data_type"] = dialect.render_type(_g(column, "type"))
        classification = _g(column, "classification")
        if classification is not None:
            col["meta"] = {"dmt": {"classification": classification}}
        tests = _column_tests(node, column, nodes)
        if tests:
            col["data_tests"] = tests
        columns.append(col)
    entry["columns"] = columns
    return entry


def _contract_columns(node, dialect):
    pk = _g(node, "primary_key")
    pk_cols = _key_columns(pk) if pk is not None else []
    checks = list(_g(node, "checks", []) or [])
    result = []
    for column in _g(node, "columns", []) or []:
        name = _g(column, "name")
        constraints = []
        if not _g(column, "nullable", True):
            constraints.append({"type": "not_null"})
        if pk_cols == [name]:
            constraints.append({"type": "primary_key"})
        pattern = re.compile(r"\b%s\b" % re.escape(name))
        for check in checks:
            expression = _g(check, "expression")
            if pattern.search(expression):
                constraints.append({"type": "check", "expression": expression})
        result.append({
            "name": name,
            "data_type": dialect.render_type(_g(column, "type")),
            "constraints": constraints,
        })
    return result


def _staging_sql(node):
    cols = [_g(c, "name") for c in _g(node, "columns", []) or []]
    return "select\n    %s\nfrom {{ source('%s', '%s') }}\n" % (
        ",\n    ".join(cols), _g(node, "schema"), _g(node, "name"))


def export(manifest, dialect, *, contracts=False, dbt_utils=True, repo_root=None):
    """Return a dict of relative path to dbt file text for ``manifest``."""
    nodes = _g(manifest, "nodes", {}) or {}
    by_schema = {}
    for node in _entities(manifest):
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
            models = []
            for node in entities:
                models.append({
                    "name": "stg_%s" % _g(node, "name"),
                    "config": {"contract": {"enforced": True}, "materialized": "view"},
                    "columns": _contract_columns(node, dialect),
                })
                files["models/%s/stg_%s.sql" % (schema, _g(node, "name"))] = _staging_sql(node)
            files["models/%s/_contracts.yml" % schema] = _dump({"version": 2, "models": models})
    return files
