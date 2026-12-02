"""Diff Engine: compares a desired manifest with a target's catalog and
lists every difference as a classified change."""

from __future__ import annotations

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect


# --------------------------------------------------------------------------
# Data
# --------------------------------------------------------------------------


@dataclass
class Change:
    kind: str
    unique_id: Optional[str]
    relation_key: Optional[str]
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
    "add_constraint",
    "drop_constraint",
    "add_index",
    "drop_index",
    "grant",
    "revoke",
]
_KIND_INDEX = {k: i for i, k in enumerate(KIND_ORDER)}

AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}
DECLARED_MODES = ("native", "informational")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load(repo_root, slug, mod_name):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, mod_name + ".py")
    package_dir = None
    if not os.path.isfile(path):
        package_dir = os.path.join(base, mod_name)
        path = os.path.join(package_dir, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(mod_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    if package_dir is not None:
        spec = importlib.util.spec_from_file_location(
            mod_name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _lower_list(values):
    return [str(v).lower() for v in (values or [])]


def _norm_default_text(value):
    return None if value is None else str(value).strip().lower()


def _text_norm(text):
    out = []
    in_string = False
    for ch in str(text):
        if ch == "'":
            in_string = not in_string
        elif ch == '"' and not in_string:
            continue
        out.append(ch)
    s = "".join(out).lower()
    s = "".join(s.split())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _normalize_tree(node):
    if isinstance(node, exp.Paren):
        return _normalize_tree(node.this)
    if isinstance(node, exp.Identifier):
        return exp.Identifier(this=str(node.name).lower(), quoted=False)
    for key, value in list(node.args.items()):
        if isinstance(value, exp.Expression):
            node.set(key, _normalize_tree(value))
        elif isinstance(value, list):
            node.set(
                key,
                [_normalize_tree(v) if isinstance(v, exp.Expression) else v for v in value],
            )
    return node


def _sqlglot_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


_PARSE_FAILED = object()


# --------------------------------------------------------------------------
# Differ
# --------------------------------------------------------------------------


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, repo_root):
        self.mt = _load(repo_root, "manifest-types", "manifest_types")
        self.ts = _load(repo_root, "type-system", "type_system")
        self.manifest = manifest
        self.catalog = catalog
        self.dialect = dialect
        self.modes = modes
        self.previous = previous
        self.caps = _g(dialect, "capabilities")
        self.read = _sqlglot_dialect(_g(dialect, "name"))
        self.parse_cache = {}
        self.entries = []  # (sort key, Change)
        self.warnings = []
        self.mnodes = _g(manifest, "nodes") or {}
        self.prev_nodes = (_g(previous, "nodes") or {}) if previous is not None else {}

    # -- utilities ---------------------------------------------------------

    def cap(self, name):
        return _g(self.caps, name)

    def rk(self, node):
        return self.mt.relation_key(node)

    def emit(self, change, sort_kind=None, sort_name=None, sub=0):
        kind = sort_kind if sort_kind is not None else change.kind
        name = sort_name
        if name is None:
            name = change.column or change.constraint or ""
        key = (change.relation_key or "", _KIND_INDEX[kind], name, sub)
        self.entries.append((key, change))

    def parse(self, text):
        cached = self.parse_cache.get(text)
        if cached is None:
            try:
                cached = _normalize_tree(sqlglot.parse_one(text, read=self.read))
            except Exception:
                cached = _PARSE_FAILED
            self.parse_cache[text] = cached
        return cached

    def equivalent(self, a, b):
        ta = self.parse(a)
        tb = self.parse(b)
        if ta is _PARSE_FAILED or tb is _PARSE_FAILED:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    # -- main --------------------------------------------------------------

    def run(self):
        cat_by_rk = {}
        for uid in sorted(_g(self.catalog, "nodes") or {}):
            node = (_g(self.catalog, "nodes") or {})[uid]
            if str(_g(node, "name")).lower() in AUDIT_TABLES:
                continue
            cat_by_rk[self.rk(node).lower()] = (uid, node)

        matched = set()
        for uid in sorted(self.mnodes):
            entity = self.mnodes[uid]
            if _g(entity, "resource_type") != "entity":
                continue
            self.entity(uid, entity, cat_by_rk, matched)

        prev_entity_rks = set()
        for node in self.prev_nodes.values():
            if _g(node, "resource_type") == "entity":
                prev_entity_rks.add(self.rk(node).lower())

        unmanaged = []
        for key in sorted(cat_by_rk):
            if key in matched:
                continue
            uid, node = cat_by_rk[key]
            crk = self.rk(node)
            if key in prev_entity_rks:
                self.emit(Change(
                    kind="drop_table", unique_id=uid, relation_key=crk,
                    classification="destructive", detail={},
                    message=f"drop table {crk}",
                ))
            else:
                unmanaged.append(crk)

        self.entries.sort(key=lambda e: e[0])
        return ChangeSet(
            changes=[c for _, c in self.entries],
            unmanaged=sorted(unmanaged),
            warnings=self.warnings,
        )

    def entity(self, uid, entity, cat_by_rk, matched):
        erk = self.rk(entity)
        key = erk.lower()
        found = cat_by_rk.get(key)
        renamed_from = _g(entity, "renamed_from")
        if found is not None:
            matched.add(key)
        elif renamed_from:
            old_rk = erk.rsplit(".", 1)[0] + "." + renamed_from
            found = cat_by_rk.get(old_rk.lower())
            if found is not None:
                matched.add(old_rk.lower())
                self.emit(Change(
                    kind="rename_table", unique_id=uid, relation_key=erk,
                    classification="safe",
                    detail={"from": renamed_from, "to": _g(entity, "name")},
                    message=f"rename table {old_rk} to {erk}",
                ))

        prev_node = self.prev_nodes.get(uid)

        if found is None:
            self.emit(Change(
                kind="create_table", unique_id=uid, relation_key=erk,
                classification="additive", detail={},
                message=f"create table {erk}",
            ))
            self.grants(uid, erk, entity, prev_node)
            return

        cat = found[1]

        if prev_node is not None:
            name = _g(self.dialect, "name")
            phys_key = _g(self.dialect, "variant") if name == "tsql" else name
            desired_phys = (_g(entity, "physical") or {}).get(phys_key) or {}
            prev_phys = (_g(prev_node, "physical") or {}).get(phys_key) or {}
            if desired_phys != prev_phys:
                self.emit(Change(
                    kind="rebuild_table", unique_id=uid, relation_key=erk,
                    classification="destructive",
                    detail={"reason": "physical options changed"},
                    message=f"rebuild table {erk}: physical options changed",
                ))
                self.grants(uid, erk, entity, prev_node)
                return

        if self.cap("comments"):
            d_desc = _g(entity, "description") or ""
            c_desc = _g(cat, "description") or ""
            if d_desc != c_desc:
                self.emit(Change(
                    kind="alter_table_comment", unique_id=uid, relation_key=erk,
                    classification="safe", detail={"from": c_desc, "to": d_desc},
                    message=f"change comment on table {erk}",
                ))

        self.columns(uid, erk, entity, cat)
        emodes = self.modes.get(uid, {})
        self.keys(uid, erk, entity, cat, emodes)
        self.checks(uid, erk, entity, cat, emodes, prev_node)
        if self.cap("indexes"):
            self.indexes(uid, erk, entity, cat)
        self.grants(uid, erk, entity, prev_node)

    # -- columns -----------------------------------------------------------

    def columns(self, uid, erk, entity, cat):
        cat_cols = {}
        cat_order = []
        for c in _g(cat, "columns") or []:
            lname = str(_g(c, "name")).lower()
            cat_cols[lname] = c
            cat_order.append(lname)
        used = set()
        pairs = []
        for d in _g(entity, "columns") or []:
            lname = str(_g(d, "name")).lower()
            if lname in cat_cols:
                used.add(lname)
                pairs.append([d, cat_cols[lname]])
            else:
                pairs.append([d, None])
        for pair in pairs:
            d = pair[0]
            rf = _g(d, "renamed_from")
            if pair[1] is None and rf and str(rf).lower() in cat_cols and str(rf).lower() not in used:
                c = cat_cols[str(rf).lower()]
                used.add(str(rf).lower())
                pair[1] = c
                self.emit(Change(
                    kind="rename_column", unique_id=uid, relation_key=erk,
                    classification="safe", column=_g(d, "name"),
                    detail={"from": _g(c, "name"), "to": _g(d, "name")},
                    message=f"rename column {erk}.{_g(c, 'name')} to {_g(d, 'name')}",
                ))
        for d, c in pairs:
            if c is None:
                req = (not _g(d, "nullable")) and _g(d, "default") is None
                self.emit(Change(
                    kind="add_column", unique_id=uid, relation_key=erk,
                    classification="additive", column=_g(d, "name"),
                    detail={"requires_empty_table": bool(req)},
                    message=f"add column {erk}.{_g(d, 'name')}",
                ))
            else:
                self.compare_column(uid, erk, d, c)
        for lname in cat_order:
            if lname not in used:
                c = cat_cols[lname]
                self.emit(Change(
                    kind="drop_column", unique_id=uid, relation_key=erk,
                    classification="destructive", column=_g(c, "name"),
                    detail={}, message=f"drop column {erk}.{_g(c, 'name')}",
                ))

    def compare_column(self, uid, erk, d, c):
        dialect = self.dialect
        col = _g(d, "name")
        to_type = dialect.normalize_physical(dialect.render_type(_g(d, "type")))
        phys = _g(_g(c, "meta") or {}, "physical_type")
        if phys is not None:
            from_type = dialect.normalize_physical(phys)
        else:
            from_type = dialect.normalize_physical(dialect.render_type(_g(c, "type")))
        if to_type != from_type:
            try:
                old_t = self.ts.parse_type(_g(c, "type"))
            except self.ts.TypeParseError:
                change = "incompatible"
            else:
                change = self.ts.classify_change(old_t, self.ts.parse_type(_g(d, "type")))
            if change != "identical":
                if change == "widening":
                    verb, cls = "widen", "safe"
                elif change == "narrowing":
                    verb, cls = "narrow", "destructive"
                else:
                    verb, cls = "change type of", "destructive"
                self.emit(Change(
                    kind="alter_column_type", unique_id=uid, relation_key=erk,
                    classification=cls, column=col,
                    detail={"from_type": from_type, "to_type": to_type, "change": change},
                    message=f"{verb} {erk}.{col} from {from_type} to {to_type}",
                ))

        d_null = bool(_g(d, "nullable"))
        if d_null != bool(_g(c, "nullable")):
            text = "drop not null on" if d_null else "set not null on"
            self.emit(Change(
                kind="alter_column_nullable", unique_id=uid, relation_key=erk,
                classification="safe", column=col, detail={"nullable": d_null},
                message=f"{text} {erk}.{col}",
            ))

        d_ident = bool(_g(d, "identity"))
        c_ident = bool(_g(c, "identity"))
        if d_ident != c_ident:
            self.warnings.append(f"cannot change identity of {erk}.{col}")
        if not d_ident and not c_ident:
            raw = _g(d, "default")
            desired_default = None
            if raw is not None:
                desired_default = dialect.normalize_default(dialect.render_default(str(raw)))
            cat_default = _g(c, "default")
            if _norm_default_text(desired_default) != _norm_default_text(cat_default):
                self.emit(Change(
                    kind="alter_column_default", unique_id=uid, relation_key=erk,
                    classification="safe", column=col,
                    detail={"from": cat_default, "to": desired_default},
                    message=f"change default of {erk}.{col} from {cat_default} to {desired_default}",
                ))

        if self.cap("comments"):
            d_desc = _g(d, "description") or ""
            c_desc = _g(c, "description") or ""
            if d_desc != c_desc:
                self.emit(Change(
                    kind="alter_column_comment", unique_id=uid, relation_key=erk,
                    classification="safe", column=col,
                    detail={"from": c_desc, "to": d_desc},
                    message=f"change comment on column {erk}.{col}",
                ))

    # -- constraints -------------------------------------------------------

    def add_constraint(self, uid, erk, kind, k, mode, sub=0):
        name = _g(k, "name")
        detail = {"mode": mode}
        if kind == "check":
            expr = _g(k, "expression")
            detail["expression"] = expr
            message = f"add check {name} on {erk}: {expr}"
        else:
            message = f"add {kind} {name} on {erk}"
        self.emit(Change(
            kind="add_constraint", unique_id=uid, relation_key=erk,
            classification="additive", constraint=name, constraint_kind=kind,
            detail=detail, message=message,
        ), sub=sub)

    def drop_constraint(self, uid, erk, kind, c, sort_kind=None, sort_name=None):
        name = _g(c, "name")
        detail = {"name": name}
        if kind == "check":
            expr = _g(c, "expression")
            detail["expression"] = expr
            message = f"drop check {name} on {erk}: {expr}"
        else:
            message = f"drop {kind} {name} on {erk}"
        self.emit(Change(
            kind="drop_constraint", unique_id=uid, relation_key=erk,
            classification="safe", constraint=name, constraint_kind=kind,
            detail=detail, message=message,
        ), sort_kind=sort_kind, sort_name=sort_name)

    def keys(self, uid, erk, entity, cat, emodes):
        pk = _g(entity, "primary_key")
        cpk = _g(cat, "primary_key")
        groups = (
            ("primary_key", [pk] if pk is not None else [], [cpk] if cpk is not None else []),
            ("unique", list(_g(entity, "unique_keys") or []), list(_g(cat, "unique_keys") or [])),
            ("foreign_key", list(_g(entity, "foreign_keys") or []), list(_g(cat, "foreign_keys") or [])),
        )
        for kind, desired, catalog_list in groups:
            used = [False] * len(catalog_list)

            def find(d, kind=kind, catalog_list=catalog_list, used=used):
                d_cols = _lower_list(_g(d, "columns"))
                if kind == "foreign_key":
                    d_ref = self.rk(self.mnodes[_g(d, "ref_unique_id")]).lower()
                    d_refcols = _lower_list(_g(d, "referenced_columns"))
                for j, c in enumerate(catalog_list):
                    if used[j] or _lower_list(_g(c, "columns")) != d_cols:
                        continue
                    if kind == "foreign_key":
                        c_ref = str(_g(c, "ref_unique_id")).split(".", 1)[-1].lower()
                        if c_ref != d_ref or _lower_list(_g(c, "referenced_columns")) != d_refcols:
                            continue
                    return j
                return None

            tests = []
            for d in desired:
                mode = emodes.get(_g(d, "name"))
                if mode in DECLARED_MODES:
                    j = find(d)
                    if j is None:
                        self.add_constraint(uid, erk, kind, d, mode)
                    else:
                        used[j] = True
                else:
                    tests.append(d)
            if not self.cap("drop_constraint"):
                for d in tests:
                    j = find(d)
                    if j is not None:
                        used[j] = True
            for j, c in enumerate(catalog_list):
                if not used[j]:
                    self.drop_constraint(uid, erk, kind, c)

    def checks(self, uid, erk, entity, cat, emodes, prev_node):
        desired = list(_g(entity, "checks") or []) + list(self.dialect.accepted_value_checks(entity))
        prev = {}
        if prev_node is not None:
            prev_checks = list(_g(prev_node, "checks") or []) + list(
                self.dialect.accepted_value_checks(prev_node)
            )
            for p in prev_checks:
                prev.setdefault(str(_g(p, "name")).lower(), _g(p, "expression"))
        catalog_list = list(_g(cat, "checks") or [])
        used = [False] * len(catalog_list)
        by_name = self.cap("constraint_names")

        def find(d):
            d_name = str(_g(d, "name")).lower()
            d_expr = _g(d, "expression")
            for j, c in enumerate(catalog_list):
                if used[j]:
                    continue
                if by_name:
                    ok = str(_g(c, "name")).lower() == d_name
                else:
                    ok = self.equivalent(d_expr, _g(c, "expression"))
                if ok:
                    return j
            return None

        tests = []
        for d in desired:
            name = _g(d, "name")
            mode = emodes.get(name)
            if mode not in DECLARED_MODES:
                tests.append(d)
                continue
            j = find(d)
            if j is None:
                self.add_constraint(uid, erk, "check", d, mode)
                continue
            used[j] = True
            lname = str(name).lower()
            if by_name and lname in prev and not self.equivalent(prev[lname], _g(d, "expression")):
                self.drop_constraint(
                    uid, erk, "check", catalog_list[j],
                    sort_kind="add_constraint", sort_name=name,
                )
                self.add_constraint(uid, erk, "check", d, mode, sub=1)
        if not self.cap("drop_constraint"):
            for d in tests:
                j = find(d)
                if j is not None:
                    used[j] = True
        for j, c in enumerate(catalog_list):
            if not used[j]:
                self.drop_constraint(uid, erk, "check", c)

    # -- indexes -----------------------------------------------------------

    def indexes(self, uid, erk, entity, cat):
        desired = {str(_g(i, "name")).lower(): i for i in _g(entity, "indexes") or []}
        actual = {str(_g(i, "name")).lower(): i for i in _g(cat, "indexes") or []}
        for lname, i in desired.items():
            c = actual.get(lname)
            if c is not None and _lower_list(_g(c, "columns")) == _lower_list(_g(i, "columns")):
                continue
            if c is not None:
                self.drop_index(uid, erk, c)
            self.emit(Change(
                kind="add_index", unique_id=uid, relation_key=erk,
                classification="safe", constraint=_g(i, "name"), detail={},
                message=f"add index {_g(i, 'name')} on {erk}",
            ))
        for lname, c in actual.items():
            if lname not in desired:
                self.drop_index(uid, erk, c)

    def drop_index(self, uid, erk, c):
        name = _g(c, "name")
        self.emit(Change(
            kind="drop_index", unique_id=uid, relation_key=erk,
            classification="safe", constraint=name, detail={"name": name},
            message=f"drop index {name} on {erk}",
        ))

    # -- grants ------------------------------------------------------------

    def grants(self, uid, erk, entity, prev_node):
        if not self.cap("grants"):
            return
        desired = _grant_pairs(entity)
        before = _grant_pairs(prev_node) if prev_node is not None else set()
        for priv, role in sorted(desired - before):
            self.emit(Change(
                kind="grant", unique_id=uid, relation_key=erk,
                classification="safe", detail={"privilege": priv, "role": role},
                message=f"grant {priv} on {erk} to {role}",
            ))
        for priv, role in sorted(before - desired):
            self.emit(Change(
                kind="revoke", unique_id=uid, relation_key=erk,
                classification="safe", detail={"privilege": priv, "role": role},
                message=f"revoke {priv} on {erk} from {role}",
            ))


def _grant_pairs(node):
    return {
        (_g(g, "privilege"), role)
        for g in (_g(node, "grants") or [])
        for role in (_g(g, "to") or [])
    }


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    """Compare a desired manifest with a catalog and return a ChangeSet."""
    return _Differ(manifest, catalog, dialect, modes, previous, repo_root).run()
