"""Reverse engineer: turn a catalog into dmt model files, one per table."""

import os
import re

import yaml

_AUDIT_TABLES = ("dmt_audit", "dmt_deploy_lock")
_TEMPLATE_START = re.compile(r"\{([{%#])")


class ReverseEngineerError(ValueError):
    """Raised when a catalog can't be turned into model files."""


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _folder(fold_case):
    if fold_case == "lower":
        return lambda s: s.lower()
    return lambda s: s


def _escape(text):
    return _TEMPLATE_START.sub(lambda m: "{{ '{" + m.group(1) + "' }}", text)


def _dump(doc):
    return yaml.safe_dump(
        doc, sort_keys=False, allow_unicode=True, width=float("inf")
    )


def _case_clash(node):
    meta = _get(node, "meta") or {}
    return meta.get("case_clash")


def _selected_nodes(catalog):
    nodes = _get(catalog, "nodes") or {}
    out = []
    for uid in sorted(nodes):
        node = nodes[uid]
        if _get(node, "resource_type") != "table":
            continue
        if str(_get(node, "name")).lower() in _AUDIT_TABLES:
            continue
        if _case_clash(node):
            continue
        out.append(node)
    return out


def _column(col, pk_columns, fold):
    out = {"name": fold(_get(col, "name")), "type": _get(col, "type")}
    if not _get(col, "nullable") and _get(col, "name") not in pk_columns:
        out["nullable"] = False
    default = _get(col, "default")
    if default is not None:
        if _get(col, "default_sql"):
            out["default"] = {"sql": default}
        else:
            out["default"] = default
    if _get(col, "identity"):
        out["identity"] = True
    description = _get(col, "description")
    if description:
        out["description"] = description
    return out


def _named(out, constraint, keep, fold):
    name = _get(constraint, "name")
    if keep and name:
        out["name"] = fold(name)
    return out


def _index_postgres(postgres):
    out = {}
    method = postgres.get("method")
    if method != "btree":
        out["method"] = method
    opclass = postgres.get("opclass") or []
    if any(entry is not None for entry in opclass):
        out["opclass"] = list(opclass)
    return out


def _entity(node, nodes, fold, keep_constraint_names, foreign_key_enforcement,
            keep_index_names):
    entity = {"name": fold(_get(node, "name")), "schema": fold(_get(node, "schema"))}
    description = _get(node, "description")
    if description:
        entity["description"] = description

    pk = _get(node, "primary_key")
    pk_columns = list(_get(pk, "columns") or []) if pk is not None else []
    entity["columns"] = [
        _column(c, pk_columns, fold) for c in (_get(node, "columns") or [])
    ]

    if pk_columns:
        cols = [fold(c) for c in pk_columns]
        pk_name = _get(pk, "name")
        if keep_constraint_names and pk_name:
            entity["primary_key"] = {"columns": cols, "name": fold(pk_name)}
        else:
            entity["primary_key"] = cols

    uks = []
    for uk in _get(node, "unique_keys") or []:
        out = _named({}, uk, keep_constraint_names, fold)
        out["columns"] = [fold(c) for c in _get(uk, "columns") or []]
        uks.append(out)
    if uks:
        entity["unique_keys"] = uks

    fks = []
    for fk in _get(node, "foreign_keys") or []:
        out = _named({}, fk, keep_constraint_names, fold)
        out["columns"] = [fold(c) for c in _get(fk, "columns") or []]
        ref_uid = _get(fk, "ref_unique_id")
        target = nodes.get(ref_uid)
        if target is not None:
            target_name = _get(target, "name")
        else:
            target_name = str(ref_uid).rsplit(".", 1)[-1]
        out["references"] = "ref('%s')" % fold(target_name)
        out["referenced_columns"] = [
            fold(c) for c in _get(fk, "referenced_columns") or []
        ]
        for key in ("on_delete", "on_update"):
            value = _get(fk, key)
            if value != "no_action":
                out[key] = value
        if foreign_key_enforcement is not None:
            out["enforcement"] = foreign_key_enforcement
        fks.append(out)
    if fks:
        entity["foreign_keys"] = fks

    checks = []
    for ck in _get(node, "checks") or []:
        out = _named({}, ck, keep_constraint_names, fold)
        out["expression"] = _get(ck, "expression")
        checks.append(out)
    if checks:
        entity["checks"] = checks

    indexes = []
    for ix in _get(node, "indexes") or []:
        out = _named({}, ix, keep_index_names, fold)
        out["columns"] = [fold(c) for c in _get(ix, "columns") or []]
        if _get(ix, "unique"):
            out["unique"] = True
        postgres = _get(ix, "postgres")
        if postgres is not None:
            options = _index_postgres(postgres)
            if options:
                out["postgres"] = options
        indexes.append(out)
    if indexes:
        entity["indexes"] = indexes

    return entity


def to_model_files(catalog, *, fold_case="preserve", keep_constraint_names=True,
                   foreign_key_enforcement=None, keep_index_names=True):
    fold = _folder(fold_case)
    nodes = _get(catalog, "nodes") or {}
    selected = _selected_nodes(catalog)

    by_name = {}
    for node in selected:
        by_name.setdefault(fold(_get(node, "name")), []).append(node)
    clashes = []
    for folded in sorted(by_name):
        group = by_name[folded]
        if len(group) > 1:
            listed = ", ".join(
                sorted("%s.%s" % (_get(n, "schema"), _get(n, "name")) for n in group)
            )
            clashes.append("tables %s fold to the same name %s" % (listed, folded))
    if clashes:
        raise ReverseEngineerError(
            "; ".join(clashes) + "; entity names must be unique per package"
        )

    files = {}
    for node in selected:
        entity = _entity(node, nodes, fold, keep_constraint_names,
                         foreign_key_enforcement, keep_index_names)
        path = "%s/%s.yml" % (entity["schema"], entity["name"])
        files[path] = _escape(_dump({"version": 1, "entities": [entity]}))
    return {path: files[path] for path in sorted(files)}


def write_model_files(files, out_dir, *, overwrite=False):
    targets = {
        rel: os.path.abspath(os.path.join(out_dir, rel)) for rel in files
    }
    existing = sorted(p for p in targets.values() if os.path.exists(p))
    if existing and not overwrite:
        raise ReverseEngineerError(
            "model files already exist: " + ", ".join(existing)
        )
    written = []
    for rel, path in targets.items():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(files[rel])
        written.append(path)
    return sorted(written)


def skipped_tables(catalog):
    nodes = _get(catalog, "nodes") or {}
    lines = set()
    for uid in nodes:
        clash = _case_clash(nodes[uid])
        if clash:
            lines.add(
                "tables %s differ only in case; dmt can't manage them, "
                "so neither was imported" % ", ".join(clash)
            )
    return sorted(lines)


def installed_extensions(catalog):
    platform = _get(catalog, "platform")
    if platform is None:
        return []
    extensions = platform["postgres"]["extensions"]
    lines = []
    for ext in sorted(extensions, key=lambda e: _get(e, "name")):
        name = _get(ext, "name")
        if name == "plpgsql":
            continue
        lines.append(
            "extension %s is installed in schema %s; add it to dmt_project.yml "
            "under postgres: extensions if the model needs it"
            % (name, _get(ext, "schema"))
        )
    return lines
