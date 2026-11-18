"""Reverse engineer: turn a catalog into dmt model files (format version 1)."""

import os

import yaml


class ReverseEngineerError(ValueError):
    """Raised when a catalog cannot be turned into model files or written."""


def _identity(s):
    return s


def _lower(s):
    return s.lower()


def _named(item, keep, f, body):
    out = {}
    if keep and item.name:
        out["name"] = f(item.name)
    out.update(body)
    return out


def _column(col, pk_cols, f):
    out = {"name": f(col.name), "type": col.type}
    if not col.nullable and col.name not in pk_cols:
        out["nullable"] = False
    if col.default is not None:
        out["default"] = col.default
    if col.identity:
        out["identity"] = True
    if col.description:
        out["description"] = col.description
    return out


def _target_name(catalog, ref_unique_id):
    target = catalog.nodes.get(ref_unique_id)
    if target is not None:
        return target.name
    return ref_unique_id.rsplit(".", 1)[-1]


def _entity(node, catalog, keep, f):
    entity = {"name": f(node.name), "schema": f(node.schema)}
    if node.description:
        entity["description"] = node.description

    pk = node.primary_key
    pk_cols = list(pk.columns) if pk is not None else []
    entity["columns"] = [_column(c, pk_cols, f) for c in node.columns]

    if pk_cols:
        folded = [f(c) for c in pk_cols]
        if keep and pk.name:
            entity["primary_key"] = {"columns": folded, "name": f(pk.name)}
        else:
            entity["primary_key"] = folded

    if node.unique_keys:
        entity["unique_keys"] = [
            _named(uk, keep, f, {"columns": [f(c) for c in uk.columns]})
            for uk in node.unique_keys
        ]

    if node.foreign_keys:
        fks = []
        for fk in node.foreign_keys:
            body = {
                "columns": [f(c) for c in fk.columns],
                "references": "ref('%s')" % f(_target_name(catalog, fk.ref_unique_id)),
                "referenced_columns": [f(c) for c in fk.referenced_columns],
            }
            if fk.on_delete != "no_action":
                body["on_delete"] = fk.on_delete
            if fk.on_update != "no_action":
                body["on_update"] = fk.on_update
            fks.append(_named(fk, keep, f, body))
        entity["foreign_keys"] = fks

    if node.checks:
        entity["checks"] = [
            _named(ck, keep, f, {"expression": ck.expression}) for ck in node.checks
        ]

    if node.indexes:
        idxs = []
        for ix in node.indexes:
            body = {"columns": [f(c) for c in ix.columns]}
            if ix.unique:
                body["unique"] = True
            idxs.append(_named(ix, keep, f, body))
        entity["indexes"] = idxs

    return entity


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True):
    f = _lower if fold_case == "lower" else _identity
    tables = [n for n in catalog.nodes.values() if n.resource_type == "table"]

    by_name = {}
    for node in tables:
        by_name.setdefault(f(node.name), []).append(node)
    clashes = []
    for folded in sorted(by_name):
        group = by_name[folded]
        if len(group) > 1:
            clashes.append(
                "%s: %s"
                % (folded, ", ".join(sorted("%s.%s" % (n.schema, n.name) for n in group)))
            )
    if clashes:
        raise ReverseEngineerError(
            "tables fold to the same entity name: " + "; ".join(clashes)
        )

    files = {}
    for node in tables:
        path = "%s/%s.yml" % (f(node.schema), f(node.name))
        doc = {
            "version": 1,
            "entities": [_entity(node, catalog, keep_constraint_names, f)],
        }
        files[path] = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
    return {p: files[p] for p in sorted(files)}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        rel: os.path.abspath(os.path.join(out_dir, rel)) for rel in files
    }
    existing = sorted(p for p in targets.values() if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "refusing to overwrite existing files: " + ", ".join(existing)
        )
    for rel, path in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(files[rel])
    return sorted(targets.values())
