"""Reverse engineer: turn a catalog into dmt model files."""

import os
import re

import yaml

_OWN_TABLES = {"dmt_audit", "dmt_deploy_lock"}
_TEMPLATE_OPEN = re.compile(r"\{[{%#]")


class ReverseEngineerError(ValueError):
    pass


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _escape(text):
    return _TEMPLATE_OPEN.sub(lambda m: "{{ '" + m.group(0) + "' }}", text)


def _entity(node, nodes, fold, keep_names, fk_enforcement, keep_index_names):
    entity = {"name": fold(_get(node, "name"))}
    schema = _get(node, "schema")
    if schema:
        entity["schema"] = fold(schema)
    description = _get(node, "description")
    if description:
        entity["description"] = description

    pk = _get(node, "primary_key")
    pk_columns = list(_get(pk, "columns") or []) if pk is not None else []
    pk_lower = {c.lower() for c in pk_columns}

    columns = []
    for col in _get(node, "columns") or []:
        name = _get(col, "name")
        out = {"name": fold(name), "type": _get(col, "type")}
        if not _get(col, "nullable", True) and name.lower() not in pk_lower:
            out["nullable"] = False
        default = _get(col, "default")
        if default is not None:
            out["default"] = default
        if _get(col, "identity", False):
            out["identity"] = True
        col_description = _get(col, "description")
        if col_description:
            out["description"] = col_description
        columns.append(out)
    entity["columns"] = columns

    if pk_columns:
        folded = [fold(c) for c in pk_columns]
        pk_name = _get(pk, "name")
        if keep_names and pk_name:
            entity["primary_key"] = {"columns": folded, "name": fold(pk_name)}
        else:
            entity["primary_key"] = folded

    unique_keys = []
    for uk in _get(node, "unique_keys") or []:
        out = {}
        uk_name = _get(uk, "name")
        if keep_names and uk_name:
            out["name"] = fold(uk_name)
        out["columns"] = [fold(c) for c in _get(uk, "columns") or []]
        unique_keys.append(out)
    if unique_keys:
        entity["unique_keys"] = unique_keys

    foreign_keys = []
    for fk in _get(node, "foreign_keys") or []:
        out = {}
        fk_name = _get(fk, "name")
        if keep_names and fk_name:
            out["name"] = fold(fk_name)
        out["columns"] = [fold(c) for c in _get(fk, "columns") or []]
        target_id = _get(fk, "ref_unique_id")
        target = nodes.get(target_id)
        if target is not None:
            target_name = _get(target, "name")
        else:
            target_name = str(target_id).rsplit(".", 1)[-1]
        out["references"] = "ref('" + fold(target_name) + "')"
        out["referenced_columns"] = [
            fold(c) for c in _get(fk, "referenced_columns") or []
        ]
        on_delete = _get(fk, "on_delete", "no_action")
        if on_delete != "no_action":
            out["on_delete"] = on_delete
        on_update = _get(fk, "on_update", "no_action")
        if on_update != "no_action":
            out["on_update"] = on_update
        if fk_enforcement is not None:
            out["enforcement"] = fk_enforcement
        foreign_keys.append(out)
    if foreign_keys:
        entity["foreign_keys"] = foreign_keys

    checks = []
    for ck in _get(node, "checks") or []:
        out = {}
        ck_name = _get(ck, "name")
        if keep_names and ck_name:
            out["name"] = fold(ck_name)
        out["expression"] = _get(ck, "expression")
        checks.append(out)
    if checks:
        entity["checks"] = checks

    indexes = []
    for ix in _get(node, "indexes") or []:
        out = {}
        ix_name = _get(ix, "name")
        if keep_index_names and ix_name:
            out["name"] = fold(ix_name)
        out["columns"] = [fold(c) for c in _get(ix, "columns") or []]
        if _get(ix, "unique", False):
            out["unique"] = True
        indexes.append(out)
    if indexes:
        entity["indexes"] = indexes

    return entity


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True,
                   foreign_key_enforcement=None, keep_index_names=True):
    if fold_case == "lower":
        def fold(s):
            return s.lower()
    else:
        def fold(s):
            return s

    nodes = _get(catalog, "nodes") or {}
    tables = []
    for node in nodes.values():
        if _get(node, "resource_type") != "table":
            continue
        if str(_get(node, "name")).lower() in _OWN_TABLES:
            continue
        tables.append(node)

    groups = {}
    for node in tables:
        groups.setdefault(fold(_get(node, "name")), []).append(node)
    clashes = []
    for folded, members in groups.items():
        if len(members) > 1:
            listed = ", ".join(
                f"{_get(n, 'schema')}.{_get(n, 'name')}" for n in members
            )
            clashes.append(f"{folded}: {listed}")
    if clashes:
        raise ReverseEngineerError(
            "tables fold to the same entity name: " + "; ".join(clashes)
        )

    files = {}
    for node in tables:
        entity = _entity(node, nodes, fold, keep_constraint_names,
                         foreign_key_enforcement, keep_index_names)
        doc = {"version": 1, "entities": [entity]}
        text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True,
                              width=float("inf"))
        path = f"{fold(str(_get(node, 'schema')))}/{entity['name']}.yml"
        files[path] = _escape(text)
    return files


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        os.path.abspath(os.path.join(out_dir, rel)): text
        for rel, text in files.items()
    }
    existing = sorted(p for p in targets if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "model files already exist: " + ", ".join(existing)
        )
    for path, text in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    return sorted(targets)
