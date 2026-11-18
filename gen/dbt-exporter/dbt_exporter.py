"""dbt Exporter: renders a dmt manifest as dbt project files."""

import re

import yaml


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _dump(doc):
    return yaml.safe_dump(doc, sort_keys=False, default_flow_style=False)


def _entities(manifest):
    nodes = _get(manifest, "nodes") or {}
    return [n for n in nodes.values() if _get(n, "resource_type") == "entity"]


def _key_columns(key):
    return list(_get(key, "columns") or [])


def _column_tests(node, column, entity_nodes):
    name = _get(column, "name")
    tests = []
    if not _get(column, "nullable", True):
        tests.append("not_null")
    keys = []
    pk = _get(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_get(node, "unique_keys") or [])
    if any(_key_columns(k) == [name] for k in keys):
        tests.append("unique")
    for fk in _get(node, "foreign_keys") or []:
        cols = list(_get(fk, "columns") or [])
        if cols != [name]:
            continue
        target = entity_nodes.get(_get(fk, "ref_unique_id"))
        if target is None:
            continue
        ref_cols = list(_get(fk, "referenced_columns") or [])
        tests.append({
            "relationships": {
                "arguments": {
                    "to": "source('%s', '%s')" % (_get(target, "schema"), _get(target, "name")),
                    "field": ref_cols[0],
                }
            }
        })
    accepted = _get(column, "accepted_values")
    if accepted is not None:
        tests.append({"accepted_values": {"arguments": {"values": list(accepted)}}})
    return tests


def _table_tests(node, dbt_utils):
    tests = []
    if not dbt_utils:
        return tests
    keys = []
    pk = _get(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_get(node, "unique_keys") or [])
    for key in keys:
        cols = _key_columns(key)
        if len(cols) > 1:
            tests.append({
                "dbt_utils.unique_combination_of_columns": {
                    "arguments": {"combination_of_columns": cols}
                }
            })
    return tests


def _source_table(node, dialect, entity_nodes, dbt_utils):
    table = {"name": _get(node, "name")}
    description = _get(node, "description")
    if description:
        table["description"] = description
    tags = _get(node, "tags")
    if tags:
        table["tags"] = list(tags)
    dmt_meta = {"unique_id": _get(node, "unique_id")}
    owner = _get(node, "owner")
    if owner is not None:
        dmt_meta["owner"] = owner
    subject_area = _get(node, "subject_area")
    if subject_area is not None:
        dmt_meta["subject_area"] = subject_area
    table["meta"] = {"dmt": dmt_meta}
    table_tests = _table_tests(node, dbt_utils)
    if table_tests:
        table["data_tests"] = table_tests
    columns = []
    for column in _get(node, "columns") or []:
        col = {"name": _get(column, "name")}
        col_description = _get(column, "description")
        if col_description:
            col["description"] = col_description
        col["data_type"] = dialect.render_type(_get(column, "type"))
        classification = _get(column, "classification")
        if classification is not None:
            col["meta"] = {"dmt": {"classification": classification}}
        col_tests = _column_tests(node, column, entity_nodes)
        if col_tests:
            col["data_tests"] = col_tests
        columns.append(col)
    table["columns"] = columns
    return table


def _column_checks(node, name):
    pattern = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")
    return [
        _get(check, "expression")
        for check in _get(node, "checks") or []
        if pattern.search(_get(check, "expression") or "")
    ]


def _contract_model(node, dialect):
    pk = _get(node, "primary_key")
    pk_cols = _key_columns(pk) if pk is not None else []
    columns = []
    for column in _get(node, "columns") or []:
        name = _get(column, "name")
        constraints = []
        if not _get(column, "nullable", True):
            constraints.append({"type": "not_null"})
        if pk_cols == [name]:
            constraints.append({"type": "primary_key"})
        for expression in _column_checks(node, name):
            constraints.append({"type": "check", "expression": expression})
        columns.append({
            "name": name,
            "data_type": dialect.render_type(_get(column, "type")),
            "constraints": constraints,
        })
    return {
        "name": "stg_%s" % _get(node, "name"),
        "config": {"contract": {"enforced": True}, "materialized": "view"},
        "columns": columns,
    }


def _staging_sql(node):
    cols = ",\n    ".join(_get(c, "name") for c in _get(node, "columns") or [])
    return "select\n    %s\nfrom {{ source('%s', '%s') }}\n" % (
        cols, _get(node, "schema"), _get(node, "name"))


def export(manifest, dialect, *, contracts=False, dbt_utils=True, repo_root=None):
    entities = _entities(manifest)
    entity_nodes = {_get(n, "unique_id"): n for n in entities}
    by_schema = {}
    for node in entities:
        by_schema.setdefault(_get(node, "schema"), []).append(node)

    files = {}
    for schema in sorted(by_schema):
        nodes = by_schema[schema]
        source = {"name": schema, "schema": schema}
        database = next((_get(n, "database") for n in nodes if _get(n, "database") is not None), None)
        if database is not None:
            source["database"] = database
        source["tables"] = [_source_table(n, dialect, entity_nodes, dbt_utils) for n in nodes]
        files["sources/%s.yml" % schema] = _dump({"version": 2, "sources": [source]})

        if contracts:
            files["models/%s/_contracts.yml" % schema] = _dump({
                "version": 2,
                "models": [_contract_model(n, dialect) for n in nodes],
            })
            for node in nodes:
                files["models/%s/stg_%s.sql" % (schema, _get(node, "name"))] = _staging_sql(node)
    return files
