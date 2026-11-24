"""Reverse engineer: turn a catalog into dmt model files."""

import os

import yaml


class ReverseEngineerError(ValueError):
    pass


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _folder(fold_case):
    if fold_case == "lower":
        return lambda s: s.lower()
    return lambda s: s


def _cols(cols, fold):
    return [fold(c) for c in (cols or [])]


def _column(col, pk_cols, fold):
    out = {"name": fold(_get(col, "name")), "type": _get(col, "type")}
    if not _get(col, "nullable", True) and _get(col, "name") not in pk_cols:
        out["nullable"] = False
    if _get(col, "default") is not None:
        out["default"] = _get(col, "default")
    if _get(col, "identity", False):
        out["identity"] = True
    if _get(col, "description", ""):
        out["description"] = _get(col, "description")
    return out


def _named(item, keep, fold):
    out = {}
    name = _get(item, "name")
    if keep and name:
        out["name"] = fold(name)
    return out


def _target_name(ref_uid, nodes):
    target = nodes.get(ref_uid)
    if target is not None:
        return _get(target, "name")
    return str(ref_uid).rsplit(".", 1)[-1]


def _entity(node, nodes, fold, keep):
    ent = {"name": fold(_get(node, "name"))}
    if _get(node, "schema"):
        ent["schema"] = fold(_get(node, "schema"))
    if _get(node, "description", ""):
        ent["description"] = _get(node, "description")

    pk = _get(node, "primary_key")
    pk_cols = list(_get(pk, "columns", []) or []) if pk is not None else []

    ent["columns"] = [_column(c, pk_cols, fold) for c in (_get(node, "columns", []) or [])]

    if pk_cols:
        pk_name = _get(pk, "name")
        if keep and pk_name:
            ent["primary_key"] = {"columns": _cols(pk_cols, fold), "name": fold(pk_name)}
        else:
            ent["primary_key"] = _cols(pk_cols, fold)

    uks = []
    for uk in _get(node, "unique_keys", []) or []:
        item = _named(uk, keep, fold)
        item["columns"] = _cols(_get(uk, "columns"), fold)
        uks.append(item)
    if uks:
        ent["unique_keys"] = uks

    fks = []
    for fk in _get(node, "foreign_keys", []) or []:
        item = _named(fk, keep, fold)
        item["columns"] = _cols(_get(fk, "columns"), fold)
        target = fold(_target_name(_get(fk, "ref_unique_id"), nodes))
        item["references"] = "ref('%s')" % target
        item["referenced_columns"] = _cols(_get(fk, "referenced_columns"), fold)
        for key in ("on_delete", "on_update"):
            value = _get(fk, key, "no_action")
            if value != "no_action":
                item[key] = value
        fks.append(item)
    if fks:
        ent["foreign_keys"] = fks

    checks = []
    for ck in _get(node, "checks", []) or []:
        item = _named(ck, keep, fold)
        item["expression"] = _get(ck, "expression")
        checks.append(item)
    if checks:
        ent["checks"] = checks

    indexes = []
    for ix in _get(node, "indexes", []) or []:
        item = _named(ix, keep, fold)
        item["columns"] = _cols(_get(ix, "columns"), fold)
        if _get(ix, "unique", False):
            item["unique"] = True
        indexes.append(item)
    if indexes:
        ent["indexes"] = indexes

    return ent


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True):
    fold = _folder(fold_case)
    nodes = _get(catalog, "nodes", {}) or {}

    tables = [n for n in nodes.values() if _get(n, "resource_type") == "table"]

    by_name = {}
    for node in tables:
        by_name.setdefault(fold(_get(node, "name")), []).append(node)
    clashes = []
    for folded, group in by_name.items():
        if len(group) > 1:
            listed = ", ".join(
                "%s.%s" % (_get(n, "schema"), _get(n, "name")) for n in group
            )
            clashes.append("%s: %s" % (folded, listed))
    if clashes:
        raise ReverseEngineerError(
            "tables fold to the same entity name: " + "; ".join(clashes)
        )

    files = {}
    for node in tables:
        ent = _entity(node, nodes, fold, keep_constraint_names)
        path = "%s/%s.yml" % (fold(_get(node, "schema")), fold(_get(node, "name")))
        files[path] = yaml.safe_dump(
            {"version": 1, "entities": [ent]},
            sort_keys=False,
            allow_unicode=True,
        )
    return files


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        os.path.abspath(os.path.join(out_dir, rel)): text for rel, text in files.items()
    }
    existing = sorted(p for p in targets if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "refusing to overwrite existing files: " + ", ".join(existing)
        )
    written = []
    for path in sorted(targets):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(targets[path])
        written.append(path)
    return written
