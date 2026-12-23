"""Reverse engineer: turn a catalog into dmt model files."""

import os
import re

import yaml


class ReverseEngineerError(ValueError):
    """Raised when a catalog cannot be turned into model files or written."""


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _folder(fold_case):
    if fold_case == "lower":
        return lambda s: s.lower() if isinstance(s, str) else s
    return lambda s: s


_TEMPLATE_TOKEN = re.compile(r"\{[{%#]")


def _escape_template(text):
    return _TEMPLATE_TOKEN.sub(lambda m: "{{ '" + m.group(0) + "' }}", text)


def _column_entry(col, pk_columns, fold):
    entry = {"name": fold(_get(col, "name")), "type": _get(col, "type")}
    if not _get(col, "nullable", True) and _get(col, "name") not in pk_columns:
        entry["nullable"] = False
    default = _get(col, "default")
    if default is not None:
        entry["default"] = default
    if _get(col, "identity", False):
        entry["identity"] = True
    description = _get(col, "description", "")
    if description:
        entry["description"] = description
    return entry


def _target_name(ref_unique_id, nodes):
    target = nodes.get(ref_unique_id)
    if target is not None:
        return _get(target, "name")
    return str(ref_unique_id).rsplit(".", 1)[-1]


def _entity(node, nodes, fold, keep_names, fk_enforcement):
    entity = {"name": fold(_get(node, "name"))}
    schema = _get(node, "schema")
    if schema:
        entity["schema"] = fold(schema)
    description = _get(node, "description", "")
    if description:
        entity["description"] = description

    pk = _get(node, "primary_key")
    pk_columns = list(_get(pk, "columns") or []) if pk is not None else []

    entity["columns"] = [
        _column_entry(col, pk_columns, fold) for col in (_get(node, "columns") or [])
    ]

    if pk_columns:
        cols = [fold(c) for c in pk_columns]
        pk_name = _get(pk, "name")
        if keep_names and pk_name:
            entity["primary_key"] = {"columns": cols, "name": fold(pk_name)}
        else:
            entity["primary_key"] = cols

    unique_keys = []
    for uk in _get(node, "unique_keys") or []:
        item = {}
        if keep_names and _get(uk, "name"):
            item["name"] = fold(_get(uk, "name"))
        item["columns"] = [fold(c) for c in (_get(uk, "columns") or [])]
        unique_keys.append(item)
    if unique_keys:
        entity["unique_keys"] = unique_keys

    foreign_keys = []
    for fk in _get(node, "foreign_keys") or []:
        item = {}
        if keep_names and _get(fk, "name"):
            item["name"] = fold(_get(fk, "name"))
        item["columns"] = [fold(c) for c in (_get(fk, "columns") or [])]
        target = fold(_target_name(_get(fk, "ref_unique_id"), nodes))
        item["references"] = "ref('" + target + "')"
        item["referenced_columns"] = [
            fold(c) for c in (_get(fk, "referenced_columns") or [])
        ]
        on_delete = _get(fk, "on_delete", "no_action")
        if on_delete != "no_action":
            item["on_delete"] = on_delete
        on_update = _get(fk, "on_update", "no_action")
        if on_update != "no_action":
            item["on_update"] = on_update
        if fk_enforcement is not None:
            item["enforcement"] = fk_enforcement
        foreign_keys.append(item)
    if foreign_keys:
        entity["foreign_keys"] = foreign_keys

    checks = []
    for ck in _get(node, "checks") or []:
        item = {}
        if keep_names and _get(ck, "name"):
            item["name"] = fold(_get(ck, "name"))
        item["expression"] = _get(ck, "expression")
        checks.append(item)
    if checks:
        entity["checks"] = checks

    indexes = []
    for ix in _get(node, "indexes") or []:
        item = {}
        if keep_names and _get(ix, "name"):
            item["name"] = fold(_get(ix, "name"))
        item["columns"] = [fold(c) for c in (_get(ix, "columns") or [])]
        if _get(ix, "unique", False):
            item["unique"] = True
        indexes.append(item)
    if indexes:
        entity["indexes"] = indexes

    return entity


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True,
                   foreign_key_enforcement=None):
    fold = _folder(fold_case)
    nodes = _get(catalog, "nodes") or {}

    by_name = {}
    for node in nodes.values():
        folded = fold(_get(node, "name"))
        by_name.setdefault(folded, []).append(node)
    clashes = []
    for folded, group in by_name.items():
        if len(group) > 1:
            listed = ", ".join(
                "%s.%s" % (_get(n, "schema"), _get(n, "name")) for n in group
            )
            clashes.append("%s (%s)" % (folded, listed))
    if clashes:
        raise ReverseEngineerError(
            "tables fold to the same entity name: " + "; ".join(sorted(clashes))
        )

    files = {}
    for node in nodes.values():
        entity = _entity(node, nodes, fold, keep_constraint_names,
                         foreign_key_enforcement)
        path = "%s/%s.yml" % (fold(_get(node, "schema")), fold(_get(node, "name")))
        text = yaml.safe_dump(
            {"version": 1, "entities": [entity]},
            sort_keys=False,
            allow_unicode=True,
            width=float("inf"),
        )
        files[path] = _escape_template(text)
    return {path: files[path] for path in sorted(files)}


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
    for path in sorted(targets):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(targets[path])
    return sorted(targets)
