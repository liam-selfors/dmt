"""dbt Exporter: renders a dmt manifest as dbt sources, contracts and staging models."""

import re

import yaml


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _dump(doc):
    return yaml.safe_dump(doc, sort_keys=False)


def _entities(manifest):
    nodes = _get(manifest, "nodes") or {}
    return [n for n in nodes.values() if _get(n, "resource_type") == "entity"]


def _single_key_columns(node):
    cols = set()
    pk = _get(node, "primary_key")
    keys = ([pk] if pk is not None else []) + list(_get(node, "unique_keys") or [])
    for key in keys:
        kc = list(_get(key, "columns") or [])
        if len(kc) == 1:
            cols.add(kc[0])
    return cols


def _pk_single_column(node):
    pk = _get(node, "primary_key")
    if pk is None:
        return None
    kc = list(_get(pk, "columns") or [])
    if len(kc) == 1:
        return kc[0]
    return None


def _column_tests(node, column, nodes, unique_cols):
    name = _get(column, "name")
    tests = []
    if not _get(column, "nullable", True):
        tests.append("not_null")
    if name in unique_cols:
        tests.append("unique")
    for fk in _get(node, "foreign_keys") or []:
        fk_cols = list(_get(fk, "columns") or [])
        if len(fk_cols) != 1 or fk_cols[0] != name:
            continue
        ref = nodes.get(_get(fk, "ref_unique_id"))
        if ref is None or _get(ref, "resource_type") != "entity":
            continue
        ref_cols = list(_get(fk, "referenced_columns") or [])
        tests.append({
            "relationships": {
                "arguments": {
                    "to": "source('%s', '%s')" % (_get(ref, "schema"), _get(ref, "name")),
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
    pk = _get(node, "primary_key")
    keys = ([pk] if pk is not None else []) + list(_get(node, "unique_keys") or [])
    for key in keys:
        kc = list(_get(key, "columns") or [])
        if len(kc) > 1:
            tests.append({
                "dbt_utils.unique_combination_of_columns": {
                    "arguments": {"combination_of_columns": kc}
                }
            })
    return tests


def _source_table(node, dialect, nodes, dbt_utils):
    table = {"name": _get(node, "name")}
    description = _get(node, "description") or ""
    if description:
        table["description"] = description
    tags = list(_get(node, "tags") or [])
    if tags:
        table["tags"] = tags
    dmt_meta = {"unique_id": _get(node, "unique_id")}
    owner = _get(node, "owner")
    if owner:
        dmt_meta["owner"] = owner
    subject_area = _get(node, "subject_area")
    if subject_area:
        dmt_meta["subject_area"] = subject_area
    table["meta"] = {"dmt": dmt_meta}
    table_tests = _table_tests(node, dbt_utils)
    if table_tests:
        table["data_tests"] = table_tests
    unique_cols = _single_key_columns(node)
    columns = []
    for column in _get(node, "columns") or []:
        entry = {"name": _get(column, "name")}
        col_desc = _get(column, "description") or ""
        if col_desc:
            entry["description"] = col_desc
        entry["data_type"] = dialect.render_type(_get(column, "type"))
        classification = _get(column, "classification")
        if classification:
            entry["meta"] = {"dmt": {"classification": classification}}
        col_tests = _column_tests(node, column, nodes, unique_cols)
        if col_tests:
            entry["data_tests"] = col_tests
        columns.append(entry)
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
    pk_col = _pk_single_column(node)
    columns = []
    for column in _get(node, "columns") or []:
        name = _get(column, "name")
        constraints = []
        if not _get(column, "nullable", True):
            constraints.append({"type": "not_null"})
        if name == pk_col:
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
    cols = [_get(c, "name") for c in _get(node, "columns") or []]
    body = ",\n".join("    %s" % c for c in cols)
    return "select\n%s\nfrom {{ source('%s', '%s') }}\n" % (
        body, _get(node, "schema"), _get(node, "name"))


def export(manifest, dialect, *, contracts=False, dbt_utils=True, repo_root=None):
    nodes = dict(_get(manifest, "nodes") or {})
    by_schema = {}
    for node in _entities(manifest):
        by_schema.setdefault(_get(node, "schema"), []).append(node)

    files = {}
    for schema in sorted(by_schema):
        entities = by_schema[schema]
        source = {"name": schema, "schema": schema}
        database = next((_get(n, "database") for n in entities if _get(n, "database")), None)
        if database:
            source["database"] = database
        source["tables"] = [_source_table(n, dialect, nodes, dbt_utils) for n in entities]
        files["sources/%s.yml" % schema] = _dump({"version": 2, "sources": [source]})

        if contracts:
            models = [_contract_model(n, dialect) for n in entities]
            files["models/%s/_contracts.yml" % schema] = _dump({"version": 2, "models": models})
            for n in entities:
                files["models/%s/stg_%s.sql" % (schema, _get(n, "name"))] = _staging_sql(n)
    return files
