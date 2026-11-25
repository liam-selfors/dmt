"""dbt exporter: renders a dmt manifest as dbt sources, contracts and staging models."""

import re

import yaml

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _dump(doc):
    return yaml.safe_dump(doc, sort_keys=False)


def _nodes(manifest):
    nodes = _g(manifest, "nodes") or {}
    return list(nodes.values())


def _entities_by_schema(manifest):
    groups = {}
    for node in _nodes(manifest):
        if _g(node, "resource_type") != "entity":
            continue
        groups.setdefault(_g(node, "schema"), []).append(node)
    return groups


def _key_columns(key):
    return list(_g(key, "columns") or [])


def _keys(node):
    keys = []
    pk = _g(node, "primary_key")
    if pk is not None:
        keys.append(pk)
    keys.extend(_g(node, "unique_keys") or [])
    return keys


def _column_tests(node, column, entity_ids):
    name = _g(column, "name")
    tests = []
    if not _g(column, "nullable", True):
        tests.append("not_null")
    for key in _keys(node):
        if _key_columns(key) == [name]:
            tests.append("unique")
            break
    for fk in _g(node, "foreign_keys") or []:
        cols = list(_g(fk, "columns") or [])
        if cols != [name]:
            continue
        target = entity_ids.get(_g(fk, "ref_unique_id"))
        if target is None:
            continue
        ref_cols = list(_g(fk, "referenced_columns") or [])
        tests.append({
            "relationships": {
                "arguments": {
                    "to": "source('%s', '%s')" % (_g(target, "schema"), _g(target, "name")),
                    "field": ref_cols[0],
                }
            }
        })
    accepted = _g(column, "accepted_values")
    if accepted is not None:
        tests.append({"accepted_values": {"arguments": {"values": list(accepted)}}})
    return tests


def _table_tests(node, dbt_utils):
    tests = []
    if not dbt_utils:
        return tests
    for key in _keys(node):
        cols = _key_columns(key)
        if len(cols) > 1:
            tests.append({
                "dbt_utils.unique_combination_of_columns": {
                    "arguments": {"combination_of_columns": cols}
                }
            })
    return tests


def _table_entry(node, dialect, dbt_utils, entity_ids):
    entry = {"name": _g(node, "name")}
    description = _g(node, "description") or ""
    if description:
        entry["description"] = description
    tags = list(_g(node, "tags") or [])
    if tags:
        entry["tags"] = tags
    dmt_meta = {"unique_id": _g(node, "unique_id")}
    owner = _g(node, "owner")
    if owner is not None:
        dmt_meta["owner"] = owner
    subject_area = _g(node, "subject_area")
    if subject_area is not None:
        dmt_meta["subject_area"] = subject_area
    entry["meta"] = {"dmt": dmt_meta}
    table_tests = _table_tests(node, dbt_utils)
    if table_tests:
        entry["data_tests"] = table_tests
    columns = []
    for column in _g(node, "columns") or []:
        col = {"name": _g(column, "name")}
        col_desc = _g(column, "description") or ""
        if col_desc:
            col["description"] = col_desc
        col["data_type"] = dialect.render_type(_g(column, "type"))
        classification = _g(column, "classification")
        if classification is not None:
            col["meta"] = {"dmt": {"classification": classification}}
        col_tests = _column_tests(node, column, entity_ids)
        if col_tests:
            col["data_tests"] = col_tests
        columns.append(col)
    entry["columns"] = columns
    return entry


def _column_checks(node, name):
    names = [_g(c, "name") for c in _g(node, "columns") or []]
    result = []
    for check in _g(node, "checks") or []:
        expression = _g(check, "expression")
        tokens = set(_IDENT.findall(expression))
        if [n for n in names if n in tokens] == [name]:
            result.append(expression)
    return result


def _contract_entry(node, dialect):
    pk = _g(node, "primary_key")
    pk_cols = _key_columns(pk) if pk is not None else []
    columns = []
    for column in _g(node, "columns") or []:
        name = _g(column, "name")
        constraints = []
        if not _g(column, "nullable", True):
            constraints.append({"type": "not_null", "warn_unsupported": False})
        if pk_cols == [name]:
            constraints.append({"type": "primary_key", "warn_unsupported": False})
        for expression in _column_checks(node, name):
            constraints.append({
                "type": "check",
                "expression": expression,
                "warn_unsupported": False,
            })
        columns.append({
            "name": name,
            "data_type": dialect.render_type(_g(column, "type")),
            "constraints": constraints,
        })
    return {
        "name": "stg_%s" % _g(node, "name"),
        "config": {"contract": {"enforced": True}, "materialized": "view"},
        "columns": columns,
    }


def _staging_sql(node, schema):
    cols = [_g(c, "name") for c in _g(node, "columns") or []]
    body = ",\n".join("    %s" % c for c in cols)
    return "select\n%s\nfrom {{ source('%s', '%s') }}\n" % (body, schema, _g(node, "name"))


def export(manifest, dialect, *, contracts=False, dbt_utils=True, repo_root=None):
    groups = _entities_by_schema(manifest)
    entity_ids = {}
    for nodes in groups.values():
        for node in nodes:
            entity_ids[_g(node, "unique_id")] = node
    files = {}
    schemas = sorted(groups)
    for schema in schemas:
        nodes = groups[schema]
        source = {"name": schema, "schema": schema}
        database = None
        for node in nodes:
            if _g(node, "database") is not None:
                database = _g(node, "database")
                break
        if database is not None:
            source["database"] = database
        source["tables"] = [_table_entry(n, dialect, dbt_utils, entity_ids) for n in nodes]
        files["sources/%s.yml" % schema] = _dump({"version": 2, "sources": [source]})
    if contracts:
        for schema in schemas:
            nodes = groups[schema]
            files["models/%s/_contracts.yml" % schema] = _dump({
                "version": 2,
                "models": [_contract_entry(n, dialect) for n in nodes],
            })
            for node in nodes:
                files["models/%s/stg_%s.sql" % (schema, _g(node, "name"))] = _staging_sql(node, schema)
    return files
