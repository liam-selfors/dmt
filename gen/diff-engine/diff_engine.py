"""Diff engine: compares a desired manifest with a target's catalog and lists
every difference as a classified change."""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect as _SqlglotDialect

KIND_ORDER = [
    "create_table",
    "drop_table",
    "rename_table",
    "rebuild_table",
    "add_column",
    "drop_column",
    "rename_column",
    "alter_column_type",
    "alter_column_nullable",
    "alter_column_default",
    "alter_table_comment",
    "alter_column_comment",
    "drop_constraint",
    "add_constraint",
    "validate_constraint",
    "add_index",
    "drop_index",
    "grant",
    "revoke",
]
_KIND_RANK = {kind: i for i, kind in enumerate(KIND_ORDER)}

AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}

_CONSTRAINT_KINDS = ("primary_key", "unique", "foreign_key", "check")


@dataclass
class Change:
    kind: str
    unique_id: str
    relation_key: str
    classification: str
    column: Optional[str] = None
    constraint: Optional[str] = None
    constraint_kind: Optional[str] = None
    detail: Dict[str, Any] = field(default_factory=dict)
    message: str = ""


@dataclass
class ChangeSet:
    changes: List[Change] = field(default_factory=list)
    unmanaged: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _lower(value):
    return str(value).lower()


def _lower_list(values):
    return [_lower(v) for v in values]


# --------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen" and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return os.path.dirname(path)


def _load(slug, module_name, repo_root):
    base = os.path.join(str(repo_root), "gen", slug)
    if repo_root is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Check expressions


def _read_dialect(name):
    try:
        _SqlglotDialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _canonical(tree):
    while tree.find(exp.Paren) is not None:
        tree = tree.transform(lambda n: n.this if isinstance(n, exp.Paren) else n)
    return tree.transform(
        lambda n: exp.Identifier(this=n.name.lower(), quoted=False)
        if isinstance(n, exp.Identifier)
        else n
    )


def _text_norm(text):
    out = []
    in_string = False
    for ch in str(text):
        if ch == "'":
            in_string = not in_string
        if ch == '"' and not in_string:
            continue
        out.append(ch)
    norm = re.sub(r"\s+", "", "".join(out).lower())
    if norm.startswith("(") and norm.endswith(")"):
        norm = norm[1:-1]
    return norm


def _literal_key(value):
    if isinstance(value, exp.Boolean):
        return ("b", bool(value.this))
    negative = isinstance(value, exp.Neg)
    inner = value.this if negative else value
    if isinstance(inner, exp.Literal) and not (negative and inner.is_string):
        return ("s" if inner.is_string else "n", ("-" if negative else "") + str(inner.this))
    return None


class _Expressions:
    def __init__(self, dialect_name):
        self.read = _read_dialect(dialect_name)
        self.cache = {}

    def parsed(self, text):
        if text not in self.cache:
            try:
                self.cache[text] = _canonical(sqlglot.parse_one(text, read=self.read))
            except Exception:
                self.cache[text] = None
        return self.cache[text]

    def equivalent(self, a, b):
        ta = self.parsed(a)
        tb = self.parsed(b)
        if ta is None or tb is None:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    def value_list(self, text):
        tree = self.parsed(text)
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column) or not tree.expressions:
            return None
        values = [_literal_key(v) for v in tree.expressions]
        if None in values:
            return None
        return tree.this.name.lower(), values


# --------------------------------------------------------------------------
# Diff


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    ts = _load("type-system", "type_system", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    return _Differ(ts, mt, manifest, catalog, dialect, modes, previous).run()


class _Differ:
    def __init__(self, ts, mt, manifest, catalog, dialect, modes, previous):
        self.ts = ts
        self.rel = mt.relation_key
        self.manifest = manifest
        self.catalog = catalog
        self.dialect = dialect
        self.caps = dialect.capabilities
        self.modes = modes
        self.prev_nodes = _get(previous, "nodes", {})
        self.exprs = _Expressions(dialect.name)
        self.result = ChangeSet()
        self.unvalidated = {}
        name = dialect.name
        self.adapter = _get(dialect, "variant") if name == "tsql" else name

    def add(self, kind, uid, key, classification, message, *, column=None,
            constraint=None, constraint_kind=None, detail=None):
        self.result.changes.append(Change(
            kind=kind, unique_id=uid, relation_key=key, classification=classification,
            column=column, constraint=constraint, constraint_kind=constraint_kind,
            detail=detail if detail is not None else {}, message=message))

    def physical(self, node):
        return _get(_get(node, "physical") or {}, self.adapter) or {}

    def run(self):
        catalog_by_key = {}
        for node in _get(self.catalog, "nodes").values():
            if _lower(_get(node, "name")) not in AUDIT_TABLES:
                catalog_by_key[_lower(self.rel(node))] = node
        prev_keys = {
            _lower(self.rel(n)) for n in self.prev_nodes.values()
            if _get(n, "resource_type") == "entity"
        }
        matched = set()

        for uid, entity in _get(self.manifest, "nodes").items():
            if _get(entity, "resource_type") != "entity":
                continue
            key = self.rel(entity)
            catalog_key = _lower(key)
            node = catalog_by_key.get(catalog_key)
            old_name = _get(entity, "renamed_from")
            old_key = None
            if node is None and old_name:
                old_key = key.rsplit(".", 1)[0] + "." + old_name
                catalog_key = _lower(old_key)
                node = catalog_by_key.get(catalog_key)
            prev = self.prev_nodes.get(uid)
            if node is None:
                self.add("create_table", uid, key, "additive", f"create table {key}")
                self.grants(uid, key, entity, prev)
                continue
            matched.add(catalog_key)
            if old_key is not None:
                self.add("rename_table", uid, key, "safe", f"rename table {old_key} to {key}",
                         detail={"from": old_name, "to": _get(entity, "name")})
            if prev is not None and self.physical(prev) != self.physical(entity):
                self.add("rebuild_table", uid, key, "destructive",
                         f"rebuild table {key}: physical options changed",
                         detail={"reason": "physical options changed"})
                self.grants(uid, key, entity, prev)
                continue
            self.compare(uid, key, entity, node, prev)
            self.grants(uid, key, entity, prev)

        for catalog_key, node in catalog_by_key.items():
            if catalog_key in matched:
                continue
            key = self.rel(node)
            if catalog_key in prev_keys:
                self.add("drop_table", _get(node, "unique_id"), key, "destructive",
                         f"drop table {key}")
            else:
                self.result.unmanaged.append(key)
        self.result.unmanaged.sort()

        self.result.changes.sort(key=lambda c: (
            c.relation_key, _KIND_RANK[c.kind], c.column or c.constraint or ""))
        self.widens()
        return self.result

    # -- per entity -------------------------------------------------------

    def compare(self, uid, key, entity, node, prev):
        self.columns(uid, key, entity, node)
        if _get(self.caps, "comments"):
            old = _get(node, "description") or ""
            new = _get(entity, "description") or ""
            if old != new:
                self.add("alter_table_comment", uid, key, "safe", f"change comment on {key}",
                         detail={"from": old, "to": new})
        self.constraints(uid, key, entity, node, prev)
        if _get(self.caps, "indexes"):
            self.indexes(uid, key, entity, node)

    def columns(self, uid, key, entity, node):
        remaining = {_lower(_get(c, "name")): c for c in _get(node, "columns")}
        pairs = []
        unmatched = []
        for col in _get(entity, "columns"):
            cat = remaining.pop(_lower(_get(col, "name")), None)
            if cat is None:
                unmatched.append(col)
            else:
                pairs.append((col, cat))
        for col in unmatched:
            name = _get(col, "name")
            old = _get(col, "renamed_from")
            cat = remaining.pop(_lower(old), None) if old else None
            if cat is None:
                requires_empty = not _get(col, "nullable") and _get(col, "default") is None
                self.add("add_column", uid, key, "additive", f"add column {key}.{name}",
                         column=name, detail={"requires_empty_table": requires_empty})
                continue
            self.add("rename_column", uid, key, "safe",
                     f"rename column {key}.{old} to {name}", column=name,
                     detail={"from": old, "to": name})
            pairs.append((col, cat))
        for cat in remaining.values():
            name = _get(cat, "name")
            self.add("drop_column", uid, key, "destructive", f"drop column {key}.{name}",
                     column=name)
        for col, cat in pairs:
            self.column(uid, key, col, cat)

    def column(self, uid, key, col, cat):
        d = self.dialect
        name = _get(col, "name")
        to_type = d.normalize_physical(d.render_type(_get(col, "type")))
        physical = _get(_get(cat, "meta") or {}, "physical_type")
        from_type = d.normalize_physical(
            physical if physical is not None else d.render_type(_get(cat, "type")))
        if from_type != to_type:
            try:
                old_type = self.ts.parse_type(_get(cat, "type"))
            except self.ts.TypeParseError:
                change = "incompatible"
            else:
                change = self.ts.classify_change(old_type, self.ts.parse_type(_get(col, "type")))
            if change != "identical":
                verb = {"widening": "widen", "narrowing": "narrow"}.get(change, "change type of")
                self.add("alter_column_type", uid, key,
                         "safe" if change == "widening" else "destructive",
                         f"{verb} {key}.{name} from {from_type} to {to_type}", column=name,
                         detail={"from_type": from_type, "to_type": to_type, "change": change})
        nullable = bool(_get(col, "nullable"))
        if nullable != bool(_get(cat, "nullable")):
            self.add("alter_column_nullable", uid, key, "safe",
                     f"set {key}.{name} nullable to {str(nullable).lower()}", column=name,
                     detail={"nullable": nullable})
        identity = bool(_get(col, "identity"))
        cat_identity = bool(_get(cat, "identity"))
        if identity != cat_identity:
            self.result.warnings.append(f"cannot change identity of {key}.{name}")
        elif not identity:
            default = _get(col, "default")
            new = None if default is None else d.normalize_default(d.render_default(str(default)))
            old = _get(cat, "default")
            if _default_key(new) != _default_key(old):
                self.add("alter_column_default", uid, key, "safe",
                         f"change default of {key}.{name} from {old} to {new}", column=name,
                         detail={"from": old, "to": new})
        if _get(self.caps, "comments"):
            old = _get(cat, "description") or ""
            new = _get(col, "description") or ""
            if old != new:
                self.add("alter_column_comment", uid, key, "safe",
                         f"change comment on {key}.{name}", column=name,
                         detail={"from": old, "to": new})

    # -- constraints --------------------------------------------------------

    def matches(self, kind, k, cat):
        if kind == "check":
            if _get(self.caps, "constraint_names"):
                return _lower(_get(k, "name")) == _lower(_get(cat, "name"))
            return self.exprs.equivalent(_get(k, "expression"), _get(cat, "expression"))
        if _lower_list(_get(k, "columns")) != _lower_list(_get(cat, "columns")):
            return False
        if kind != "foreign_key":
            return True
        ref_node = _get(self.manifest, "nodes")[_get(k, "ref_unique_id")]
        cat_ref = re.sub(r"^table\.", "", str(_get(cat, "ref_unique_id")))
        return (_lower(self.rel(ref_node)) == _lower(cat_ref)
                and _lower_list(_get(k, "referenced_columns"))
                == _lower_list(_get(cat, "referenced_columns")))

    def constraints(self, uid, key, entity, node, prev):
        mode_of = self.modes.get(uid, {})
        unvalidated = {_lower(n) for n in (_get(_get(node, "meta") or {}, "unvalidated_constraints") or [])}
        self.unvalidated[uid] = unvalidated

        desired = []
        pk = _get(entity, "primary_key")
        if pk is not None:
            desired.append(("primary_key", pk))
        desired += [("unique", u) for u in _get(entity, "unique_keys")]
        desired += [("foreign_key", f) for f in _get(entity, "foreign_keys")]
        desired += [("check", c) for c in
                    list(_get(entity, "checks")) + list(self.dialect.accepted_value_checks(entity))]

        cat_pk = _get(node, "primary_key")
        pools = {
            "primary_key": [p for p in [cat_pk] if p is not None],
            "unique": list(_get(node, "unique_keys")),
            "foreign_key": list(_get(node, "foreign_keys")),
            "check": list(_get(node, "checks")),
        }

        prev_checks = {}
        if prev is not None:
            for c in list(_get(prev, "checks")) + list(self.dialect.accepted_value_checks(prev)):
                prev_checks[_lower(_get(c, "name"))] = _get(c, "expression")

        for kind, k in desired:
            mode = mode_of.get(_get(k, "name"))
            if mode not in ("native", "informational"):
                continue
            name = _get(k, "name")
            cat = next((c for c in pools[kind] if self.matches(kind, k, c)), None)
            if (cat is not None and kind == "check" and _get(self.caps, "constraint_names")
                    and _lower(name) in prev_checks
                    and not self.exprs.equivalent(prev_checks[_lower(name)], _get(k, "expression"))):
                cat = None
            if cat is None:
                self.add_constraint(uid, key, kind, k, mode)
                continue
            pools[kind].remove(cat)
            cat_name = _get(cat, "name")
            if mode == "native" and kind in ("check", "foreign_key") and _lower(cat_name) in unvalidated:
                self.add("validate_constraint", uid, key, "safe",
                         f"validate {kind} {cat_name} on {key}", constraint=name,
                         constraint_kind=kind, detail={"name": cat_name})

        if not _get(self.caps, "drop_constraint"):
            for kind, k in desired:
                if mode_of.get(_get(k, "name")) != "test":
                    continue
                cat = next((c for c in pools[kind] if self.matches(kind, k, c)), None)
                if cat is not None:
                    pools[kind].remove(cat)

        for kind in _CONSTRAINT_KINDS:
            for cat in pools[kind]:
                cat_name = _get(cat, "name")
                detail = {"name": cat_name}
                message = f"drop {kind} {cat_name} on {key}"
                if kind == "check":
                    detail["expression"] = _get(cat, "expression")
                    message += f": {detail['expression']}"
                self.add("drop_constraint", uid, key, "safe", message, constraint=cat_name,
                         constraint_kind=kind, detail=detail)

    def add_constraint(self, uid, key, kind, k, mode):
        name = _get(k, "name")
        detail = {"mode": mode}
        message = f"add {kind} {name} on {key}"
        if kind == "check":
            detail["expression"] = _get(k, "expression")
            message += f": {detail['expression']}"
        self.add("add_constraint", uid, key, "additive", message, constraint=name,
                 constraint_kind=kind, detail=detail)

    def widens(self):
        drops = {}
        for ch in self.result.changes:
            if ch.kind == "drop_constraint" and ch.constraint_kind == "check":
                drops.setdefault(ch.unique_id, []).append(ch)
        for ch in self.result.changes:
            if not (ch.kind == "add_constraint" and ch.constraint_kind == "check"
                    and ch.detail["mode"] == "native"):
                continue
            new = self.exprs.value_list(ch.detail["expression"])
            if new is None:
                continue
            for dropped in drops.get(ch.unique_id, []):
                if _lower(dropped.detail["name"]) in self.unvalidated[ch.unique_id]:
                    continue
                old = self.exprs.value_list(dropped.detail["expression"])
                if old is not None and old[0] == new[0] and all(v in new[1] for v in old[1]):
                    ch.detail["widens"] = dropped.detail["name"]
                    break

    # -- indexes and grants -------------------------------------------------

    def indexes(self, uid, key, entity, node):
        desired = {_lower(_get(i, "name")): i for i in _get(entity, "indexes")}
        actual = {_lower(_get(i, "name")): i for i in _get(node, "indexes")}
        for lname, idx in desired.items():
            cat = actual.get(lname)
            name = _get(idx, "name")
            if cat is not None and _lower_list(_get(cat, "columns")) != _lower_list(_get(idx, "columns")):
                self.drop_index(uid, key, cat)
            if cat is None or _lower_list(_get(cat, "columns")) != _lower_list(_get(idx, "columns")):
                self.add("add_index", uid, key, "safe", f"add index {name} on {key}",
                         constraint=name, constraint_kind="index")
        for lname, cat in actual.items():
            if lname not in desired:
                self.drop_index(uid, key, cat)

    def drop_index(self, uid, key, cat):
        name = _get(cat, "name")
        self.add("drop_index", uid, key, "safe", f"drop index {name} on {key}",
                 constraint=name, constraint_kind="index", detail={"name": name})

    def grants(self, uid, key, entity, prev):
        if not _get(self.caps, "grants"):
            return
        new = _grant_pairs(entity)
        old = _grant_pairs(prev)
        for privilege, role in sorted(new - old):
            self.add("grant", uid, key, "safe", f"grant {privilege} on {key} to {role}",
                     detail={"privilege": privilege, "role": role})
        for privilege, role in sorted(old - new):
            self.add("revoke", uid, key, "safe", f"revoke {privilege} on {key} from {role}",
                     detail={"privilege": privilege, "role": role})


def _default_key(value):
    return None if value is None else str(value).strip().lower()


def _grant_pairs(node):
    return {
        (_get(g, "privilege"), role)
        for g in (_get(node, "grants", []) or [])
        for role in (_get(g, "to") or [])
    }
