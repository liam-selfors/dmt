"""Reverse engineer: turn a catalog into dmt model files (format version 1)."""

import os

import yaml


class ReverseEngineerError(ValueError):
    """Raised when a catalog cannot be turned into model files or written."""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _folder(fold_case):
    if fold_case == "lower":
        return lambda s: s.lower()
    return lambda s: s


def _ref_name(fk, nodes, fold):
    target_id = _get(fk, "ref_unique_id")
    target = nodes.get(target_id)
    if target is not None:
        return fold(_get(target, "name"))
    return fold(str(target_id).rsplit(".", 1)[-1])


def _column(col, pk_cols, fold):
    out = {"name": fold(_get(col, "name")), "type": _get(col, "type")}
    if not _get(col, "nullable") and _get(col, "name") not in pk_cols:
        out["nullable"] = False
    if _get(col, "default") is not None:
        out["default"] = _get(col, "default")
    if _get(col, "identity"):
        out["identity"] = True
    if _get(col, "description"):
        out["description"] = _get(col, "description")
    return out


def _entity(node, nodes, fold, keep):
    ent = {"name": fold(_get(node, "name"))}
    if _get(node, "schema") is not None:
        ent["schema"] = fold(_get(node, "schema"))
    if _get(node, "description"):
        ent["description"] = _get(node, "description")

    pk = _get(node, "primary_key")
    pk_cols = list(_get(pk, "columns") or []) if pk is not None else []
    ent["columns"] = [_column(c, pk_cols, fold) for c in (_get(node, "columns") or [])]

    if pk is not None:
        cols = [fold(c) for c in pk_cols]
        if keep:
            ent["primary_key"] = {"columns": cols, "name": fold(_get(pk, "name"))}
        else:
            ent["primary_key"] = cols

    uks = []
    for uk in _get(node, "unique_keys") or []:
        item = {}
        if keep:
            item["name"] = fold(_get(uk, "name"))
        item["columns"] = [fold(c) for c in (_get(uk, "columns") or [])]
        uks.append(item)
    if uks:
        ent["unique_keys"] = uks

    fks = []
    for fk in _get(node, "foreign_keys") or []:
        item = {}
        if keep:
            item["name"] = fold(_get(fk, "name"))
        item["columns"] = [fold(c) for c in (_get(fk, "columns") or [])]
        item["references"] = "ref('%s')" % _ref_name(fk, nodes, fold)
        item["referenced_columns"] = [fold(c) for c in (_get(fk, "referenced_columns") or [])]
        if _get(fk, "on_delete") != "no_action":
            item["on_delete"] = _get(fk, "on_delete")
        if _get(fk, "on_update") != "no_action":
            item["on_update"] = _get(fk, "on_update")
        fks.append(item)
    if fks:
        ent["foreign_keys"] = fks

    checks = []
    for ck in _get(node, "checks") or []:
        item = {}
        if keep:
            item["name"] = fold(_get(ck, "name"))
        item["expression"] = _get(ck, "expression")
        checks.append(item)
    if checks:
        ent["checks"] = checks

    indexes = []
    for ix in _get(node, "indexes") or []:
        item = {}
        if keep:
            item["name"] = fold(_get(ix, "name"))
        item["columns"] = [fold(c) for c in (_get(ix, "columns") or [])]
        if _get(ix, "unique"):
            item["unique"] = True
        indexes.append(item)
    if indexes:
        ent["indexes"] = indexes

    return ent


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True):
    fold = _folder(fold_case)
    nodes = dict(_get(catalog, "nodes") or {})
    tables = [n for n in nodes.values() if _get(n, "resource_type") == "table"]

    by_name = {}
    for n in tables:
        key = fold(_get(n, "name")).lower()
        by_name.setdefault(key, []).append(
            "%s.%s" % (_get(n, "schema"), _get(n, "name"))
        )
    clashes = sorted(
        label for labels in by_name.values() if len(labels) > 1 for label in labels
    )
    if clashes:
        raise ReverseEngineerError(
            "tables fold to the same entity name: " + ", ".join(clashes)
        )

    files = {}
    for n in tables:
        path = "%s/%s.yml" % (fold(_get(n, "schema")), fold(_get(n, "name")))
        doc = {
            "version": 1,
            "entities": [_entity(n, nodes, fold, keep_constraint_names)],
        }
        files[path] = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
    return {p: files[p] for p in sorted(files)}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        os.path.abspath(os.path.join(out_dir, rel)): text for rel, text in files.items()
    }
    existing = sorted(p for p in targets if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "refusing to overwrite existing files: " + ", ".join(existing)
        )
    for path in sorted(targets):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(targets[path])
    return sorted(targets)
