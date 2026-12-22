"""Reverse engineer: turn a catalog into dmt model files, one per table."""

import os

import yaml

__all__ = ["to_model_files", "write_model_files", "ReverseEngineerError"]

_TEMPLATE_OPENERS = {
    "{{": "{{ '{{' }}",
    "{%": "{{ '{%' }}",
    "{#": "{{ '{#' }}",
}


class ReverseEngineerError(ValueError):
    """Raised when a catalog cannot be turned into model files or written."""


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _escape(text):
    out = []
    i = 0
    n = len(text)
    while i < n:
        pair = text[i:i + 2]
        if pair in _TEMPLATE_OPENERS:
            out.append(_TEMPLATE_OPENERS[pair])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True):
    def fold(name):
        if fold_case == "lower":
            return name.lower()
        return name

    def fold_list(names):
        return [fold(c) for c in (names or [])]

    nodes = _get(catalog, "nodes") or {}
    tables = [
        (uid, node)
        for uid, node in sorted(nodes.items())
        if _get(node, "resource_type") == "table"
    ]

    by_name = {}
    for uid, node in tables:
        by_name.setdefault(fold(_get(node, "name")), []).append(uid)
    clashes = [uids for uids in by_name.values() if len(uids) > 1]
    if clashes:
        listed = "; ".join(", ".join(uids) for uids in clashes)
        raise ReverseEngineerError(
            "tables whose names fold to the same entity name: " + listed
        )

    def target_name(ref_uid):
        target = nodes.get(ref_uid)
        if target is not None:
            return fold(_get(target, "name"))
        return fold(ref_uid.split(".")[-1])

    def with_name(entry, constraint):
        name = _get(constraint, "name")
        if keep_constraint_names and name:
            entry["name"] = fold(name)
        return entry

    files = {}
    for uid, node in tables:
        name = fold(_get(node, "name"))
        schema = _get(node, "schema")
        pk = _get(node, "primary_key")
        pk_cols = fold_list(_get(pk, "columns")) if pk is not None else []

        entity = {"name": name}
        if schema:
            entity["schema"] = fold(schema)
        description = _get(node, "description")
        if description:
            entity["description"] = description

        columns = []
        for col in _get(node, "columns") or []:
            col_name = fold(_get(col, "name"))
            c = {"name": col_name, "type": _get(col, "type")}
            if not _get(col, "nullable", True) and col_name not in pk_cols:
                c["nullable"] = False
            default = _get(col, "default")
            if default is not None:
                c["default"] = default
            if _get(col, "identity", False):
                c["identity"] = True
            col_desc = _get(col, "description")
            if col_desc:
                c["description"] = col_desc
            columns.append(c)
        if columns:
            entity["columns"] = columns

        if pk_cols:
            pk_name = _get(pk, "name")
            if keep_constraint_names and pk_name:
                entity["primary_key"] = {"columns": pk_cols, "name": fold(pk_name)}
            else:
                entity["primary_key"] = pk_cols

        unique_keys = [
            dict(with_name({}, uk), columns=fold_list(_get(uk, "columns")))
            for uk in _get(node, "unique_keys") or []
        ]
        if unique_keys:
            entity["unique_keys"] = unique_keys

        foreign_keys = []
        for fk in _get(node, "foreign_keys") or []:
            entry = with_name({}, fk)
            entry["columns"] = fold_list(_get(fk, "columns"))
            entry["references"] = "ref('%s')" % target_name(_get(fk, "ref_unique_id"))
            entry["referenced_columns"] = fold_list(_get(fk, "referenced_columns"))
            for action in ("on_delete", "on_update"):
                value = _get(fk, action, "no_action")
                if value != "no_action":
                    entry[action] = value
            foreign_keys.append(entry)
        if foreign_keys:
            entity["foreign_keys"] = foreign_keys

        checks = [
            dict(with_name({}, ck), expression=_get(ck, "expression"))
            for ck in _get(node, "checks") or []
        ]
        if checks:
            entity["checks"] = checks

        indexes = []
        for ix in _get(node, "indexes") or []:
            entry = with_name({}, ix)
            entry["columns"] = fold_list(_get(ix, "columns"))
            if _get(ix, "unique", False):
                entry["unique"] = True
            indexes.append(entry)
        if indexes:
            entity["indexes"] = indexes

        text = yaml.safe_dump(
            {"version": 1, "entities": [entity]},
            sort_keys=False,
            allow_unicode=True,
            width=float("inf"),
        )
        path = "%s/%s.yml" % (fold(schema), name)
        files[path] = _escape(text)

    return {path: files[path] for path in sorted(files)}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        rel: os.path.abspath(os.path.join(out_dir, rel)) for rel in files
    }
    existing = sorted(p for p in targets.values() if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "refusing to overwrite existing files: " + ", ".join(existing)
        )
    written = []
    for rel, path in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(files[rel])
        written.append(path)
    return sorted(written)
