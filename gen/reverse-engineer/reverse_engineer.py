"""Turn a catalog into dmt model files, one file per table."""

import os
import re

import yaml


class ReverseEngineerError(ValueError):
    """Raised when a catalog cannot be turned into model files or written."""


_TEMPLATE_START = re.compile(r"\{[{%#]")


def _escape_template(text):
    # Left to right, non-overlapping: each "{{", "{%" and "{#" becomes an
    # expression that renders back to exactly those two characters.
    return _TEMPLATE_START.sub(lambda m: "{{ '" + m.group(0) + "' }}", text)


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True,
                   foreign_key_enforcement=None):
    if fold_case == "lower":
        def fold(name):
            return name.lower()
    else:
        def fold(name):
            return name

    nodes = catalog.nodes

    by_name = {}
    for node in nodes.values():
        by_name.setdefault(fold(node.name), []).append(node)
    clashes = []
    for folded in sorted(by_name):
        group = by_name[folded]
        if len(group) > 1:
            clashes.append(", ".join(sorted(f"{n.schema}.{n.name}" for n in group)))
    if clashes:
        raise ReverseEngineerError(
            "tables whose names fold to the same entity name: " + "; ".join(clashes))

    def named(entry, name):
        if keep_constraint_names and name:
            entry["name"] = fold(name)
        return entry

    files = {}
    for node in nodes.values():
        pk = node.primary_key
        pk_columns = set(pk.columns) if pk is not None else set()

        entity = {"name": fold(node.name), "schema": fold(node.schema)}
        if node.description:
            entity["description"] = node.description

        columns = []
        for col in node.columns:
            c = {"name": fold(col.name), "type": col.type}
            if not col.nullable and col.name not in pk_columns:
                c["nullable"] = False
            if col.default is not None:
                c["default"] = col.default
            if col.identity:
                c["identity"] = True
            if col.description:
                c["description"] = col.description
            columns.append(c)
        entity["columns"] = columns

        if pk is not None:
            pk_cols = [fold(c) for c in pk.columns]
            if keep_constraint_names and pk.name:
                entity["primary_key"] = {"columns": pk_cols, "name": fold(pk.name)}
            else:
                entity["primary_key"] = pk_cols

        if node.unique_keys:
            entity["unique_keys"] = [
                named({}, uk.name) | {"columns": [fold(c) for c in uk.columns]}
                for uk in node.unique_keys
            ]

        if node.foreign_keys:
            fks = []
            for fk in node.foreign_keys:
                target = nodes.get(fk.ref_unique_id)
                if target is not None:
                    target_name = target.name
                else:
                    target_name = fk.ref_unique_id.rsplit(".", 1)[-1]
                entry = named({}, fk.name)
                entry["columns"] = [fold(c) for c in fk.columns]
                entry["references"] = f"ref('{fold(target_name)}')"
                entry["referenced_columns"] = [fold(c) for c in fk.referenced_columns]
                if fk.on_delete != "no_action":
                    entry["on_delete"] = fk.on_delete
                if fk.on_update != "no_action":
                    entry["on_update"] = fk.on_update
                if foreign_key_enforcement is not None:
                    entry["enforcement"] = foreign_key_enforcement
                fks.append(entry)
            entity["foreign_keys"] = fks

        if node.checks:
            entity["checks"] = [
                named({}, ck.name) | {"expression": ck.expression}
                for ck in node.checks
            ]

        if node.indexes:
            indexes = []
            for ix in node.indexes:
                entry = named({}, ix.name)
                entry["columns"] = [fold(c) for c in ix.columns]
                if ix.unique:
                    entry["unique"] = True
                indexes.append(entry)
            entity["indexes"] = indexes

        doc = {"version": 1, "entities": [entity]}
        text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
        path = f"{fold(node.schema)}/{fold(node.name)}.yml"
        files[path] = _escape_template(text)

    return {path: files[path] for path in sorted(files)}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {os.path.abspath(os.path.join(out_dir, rel)): text
               for rel, text in files.items()}
    existing = sorted(p for p in targets if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "model files already exist: " + ", ".join(existing))
    for path in sorted(targets):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(targets[path])
    return sorted(targets)
