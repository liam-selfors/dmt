"""Reverse engineer: turn a catalog into dmt model files (YAML text)."""

import os
import re

import yaml


class ReverseEngineerError(ValueError):
    """Raised when a catalog cannot be turned into model files."""


_AUDIT_TABLES = ("dmt_audit", "dmt_deploy_lock")
_TEMPLATE_OPEN = re.compile(r"\{[{%#]")


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _nodes(catalog):
    return _g(catalog, "nodes", {}) or {}


def _is_clash(node):
    return bool((_g(node, "meta", {}) or {}).get("case_clash"))


def _escape_template(text):
    return _TEMPLATE_OPEN.sub(lambda m: "{{ '" + m.group(0) + "' }}", text)


def _entity(node, nodes, fold, keep_names, fk_enforcement, keep_index_names):
    entity = {"name": fold(_g(node, "name"))}
    schema = _g(node, "schema")
    if schema:
        entity["schema"] = fold(schema)
    description = _g(node, "description")
    if description:
        entity["description"] = description

    pk = _g(node, "primary_key")
    pk_columns = list(_g(pk, "columns", []) or []) if pk is not None else []

    columns = []
    for col in _g(node, "columns", []) or []:
        out = {"name": fold(_g(col, "name")), "type": _g(col, "type")}
        if not _g(col, "nullable", True) and _g(col, "name") not in pk_columns:
            out["nullable"] = False
        if _g(col, "default") is not None:
            out["default"] = _g(col, "default")
        if _g(col, "identity", False):
            out["identity"] = True
        if _g(col, "description"):
            out["description"] = _g(col, "description")
        columns.append(out)
    if columns:
        entity["columns"] = columns

    if pk is not None and pk_columns:
        folded = [fold(c) for c in pk_columns]
        if keep_names and _g(pk, "name"):
            entity["primary_key"] = {"columns": folded, "name": fold(_g(pk, "name"))}
        else:
            entity["primary_key"] = folded

    unique_keys = []
    for uk in _g(node, "unique_keys", []) or []:
        out = {}
        if keep_names and _g(uk, "name"):
            out["name"] = fold(_g(uk, "name"))
        out["columns"] = [fold(c) for c in _g(uk, "columns", []) or []]
        unique_keys.append(out)
    if unique_keys:
        entity["unique_keys"] = unique_keys

    foreign_keys = []
    for fk in _g(node, "foreign_keys", []) or []:
        out = {}
        if keep_names and _g(fk, "name"):
            out["name"] = fold(_g(fk, "name"))
        out["columns"] = [fold(c) for c in _g(fk, "columns", []) or []]
        target_id = _g(fk, "ref_unique_id")
        target = nodes.get(target_id)
        if target is not None:
            target_name = _g(target, "name")
        else:
            target_name = str(target_id).rsplit(".", 1)[-1]
        out["references"] = "ref('%s')" % fold(target_name)
        out["referenced_columns"] = [
            fold(c) for c in _g(fk, "referenced_columns", []) or []
        ]
        on_delete = _g(fk, "on_delete", "no_action")
        if on_delete != "no_action":
            out["on_delete"] = on_delete
        on_update = _g(fk, "on_update", "no_action")
        if on_update != "no_action":
            out["on_update"] = on_update
        if fk_enforcement is not None:
            out["enforcement"] = fk_enforcement
        foreign_keys.append(out)
    if foreign_keys:
        entity["foreign_keys"] = foreign_keys

    checks = []
    for ck in _g(node, "checks", []) or []:
        out = {}
        if keep_names and _g(ck, "name"):
            out["name"] = fold(_g(ck, "name"))
        out["expression"] = _g(ck, "expression")
        checks.append(out)
    if checks:
        entity["checks"] = checks

    indexes = []
    for ix in _g(node, "indexes", []) or []:
        out = {}
        if keep_index_names and _g(ix, "name"):
            out["name"] = fold(_g(ix, "name"))
        out["columns"] = [fold(c) for c in _g(ix, "columns", []) or []]
        if _g(ix, "unique", False):
            out["unique"] = True
        indexes.append(out)
    if indexes:
        entity["indexes"] = indexes

    return entity


def to_model_files(
    catalog,
    *,
    fold_case="preserve",
    keep_constraint_names=True,
    foreign_key_enforcement=None,
    keep_index_names=True,
):
    if fold_case == "lower":
        fold = lambda s: s.lower() if isinstance(s, str) else s  # noqa: E731
    else:
        fold = lambda s: s  # noqa: E731

    nodes = _nodes(catalog)
    tables = []
    for node in nodes.values():
        name = _g(node, "name")
        if str(name).lower() in _AUDIT_TABLES:
            continue
        if _is_clash(node):
            continue
        tables.append(node)

    by_name = {}
    for node in tables:
        by_name.setdefault(fold(_g(node, "name")), []).append(node)
    clashes = []
    for folded, group in sorted(by_name.items()):
        if len(group) > 1:
            listed = sorted("%s.%s" % (_g(n, "schema"), _g(n, "name")) for n in group)
            clashes.append(
                "tables %s fold to the same name %r" % (", ".join(listed), folded)
            )
    if clashes:
        raise ReverseEngineerError(
            "; ".join(clashes) + "; entity names are unique per package"
        )

    out = {}
    for node in tables:
        entity = _entity(
            node, nodes, fold, keep_constraint_names,
            foreign_key_enforcement, keep_index_names,
        )
        path = "%s/%s.yml" % (fold(_g(node, "schema")), fold(_g(node, "name")))
        text = yaml.safe_dump(
            {"version": 1, "entities": [entity]},
            sort_keys=False,
            allow_unicode=True,
            width=float("inf"),
        )
        out[path] = _escape_template(text)
    return {path: out[path] for path in sorted(out)}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        rel: os.path.abspath(os.path.join(out_dir, rel)) for rel in files
    }
    existing = sorted(p for p in targets.values() if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "model files already exist: " + ", ".join(existing)
        )
    for rel, path in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(files[rel])
    return sorted(targets.values())


def skipped_tables(catalog):
    groups = set()
    for node in _nodes(catalog).values():
        if _is_clash(node):
            groups.add(tuple(_g(node, "meta")["case_clash"]))
    return sorted(
        "tables %s differ only in case; dmt can't manage them, so neither was imported"
        % ", ".join(group)
        for group in groups
    )
