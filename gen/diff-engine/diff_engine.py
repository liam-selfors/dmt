"""Diff engine: compares a desired manifest with a target catalog and lists
every difference as a classified change."""

import copy
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect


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
_KIND_INDEX = {k: i for i, k in enumerate(KIND_ORDER)}

_CLASS = {
    "create_table": "additive",
    "drop_table": "destructive",
    "rename_table": "safe",
    "rebuild_table": "destructive",
    "add_column": "additive",
    "drop_column": "destructive",
    "rename_column": "safe",
    "alter_column_nullable": "safe",
    "alter_column_default": "safe",
    "alter_table_comment": "safe",
    "alter_column_comment": "safe",
    "drop_constraint": "safe",
    "add_constraint": "additive",
    "validate_constraint": "safe",
    "add_index": "safe",
    "drop_index": "safe",
    "grant": "safe",
    "revoke": "safe",
}

_AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}
_DECLARED = ("native", "informational")
_TYPE_VERBS = {"widening": "widen", "narrowing": "narrow", "incompatible": "change type of"}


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


# ---------------------------------------------------------------------------
# dependency loading


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(module_name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        pkg = os.path.join(base, module_name)
        path = os.path.join(pkg, "__init__.py")
        search = [pkg]
    existing = sys.modules.get(module_name)
    if existing is not None:
        ef = getattr(existing, "__file__", None)
        if ef and os.path.realpath(ef) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _lower_list(values):
    return [str(v).lower() for v in (values or [])]


def _renamed(node, name):
    c = copy.copy(node)
    if isinstance(c, dict):
        c["name"] = name
    else:
        c.name = name
    return c


def _ch(kind, uid, rk, message, *, classification=None, column=None,
        constraint=None, constraint_kind=None, detail=None):
    return Change(
        kind=kind,
        unique_id=uid,
        relation_key=rk,
        classification=classification or _CLASS[kind],
        column=column,
        constraint=constraint,
        constraint_kind=constraint_kind,
        detail=detail if detail is not None else {},
        message=message,
    )


def _sqlglot_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _unparen(node):
    while isinstance(node, exp.Paren):
        node = node.this
    return node


def _unquote(node):
    if isinstance(node, exp.Identifier):
        return exp.Identifier(this=node.name.lower(), quoted=False)
    return node


def _canon(tree):
    while tree.find(exp.Paren) is not None:
        tree = tree.transform(_unparen)
    return tree.transform(_unquote)


def _textnorm(text):
    out = []
    in_str = False
    for ch in text:
        if ch == "'":
            in_str = not in_str
        elif ch == '"' and not in_str:
            continue
        out.append(ch)
    s = "".join("".join(out).lower().split())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _equivalent(a, b, read):
    try:
        ta = sqlglot.parse_one(a, read=read)
        tb = sqlglot.parse_one(b, read=read)
    except Exception:
        return _textnorm(a) == _textnorm(b)
    return _canon(ta) == _canon(tb)


def _match(cands, kept, pred):
    for c in cands:
        if id(c) not in kept and pred(c):
            return c
    return None


def _grant_pairs(node):
    pairs = set()
    for g in _get(node, "grants") or []:
        for role in _get(g, "to") or []:
            pairs.add((_get(g, "privilege"), role))
    return pairs


def _cmp_default(value):
    return None if value is None else str(value).strip().lower()


# ---------------------------------------------------------------------------
# main entry point


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)
    ts = _load("type_system", "type-system", repo_root)
    eng = _Engine(mt, ts, manifest, dialect, modes, previous)

    cat_by_rk = {}
    for node in (_get(catalog, "nodes") or {}).values():
        if str(_get(node, "name")).lower() in _AUDIT_TABLES:
            continue
        cat_by_rk[eng.rel(node)] = node

    prev_nodes = _get(previous, "nodes") if previous is not None else {}
    prev_rks = set()
    for node in prev_nodes.values():
        if _get(node, "resource_type") == "entity":
            prev_rks.add(eng.rel(node))

    used = set()
    for entity in (_get(manifest, "nodes") or {}).values():
        if _get(entity, "resource_type") != "entity":
            continue
        uid = _get(entity, "unique_id")
        rk = eng.rel(entity)
        prev = prev_nodes.get(uid)
        cat = cat_by_rk.get(rk)
        cat_rk = rk
        if cat is None and _get(entity, "renamed_from"):
            old_name = _get(entity, "renamed_from")
            old_rk = eng.rel(_renamed(entity, old_name))
            cat = cat_by_rk.get(old_rk)
            if cat is not None:
                cat_rk = old_rk
                eng.out.append(_ch(
                    "rename_table", uid, rk,
                    "rename table %s to %s" % (old_rk, rk),
                    detail={"from": old_name, "to": _get(entity, "name")},
                ))
        if cat is None:
            eng.out.append(_ch("create_table", uid, rk, "create table %s" % rk))
            eng.grants(entity, prev, uid, rk)
            continue
        used.add(cat_rk)
        eng.compare(entity, cat, prev, uid, rk)

    unmanaged = []
    for rk, node in cat_by_rk.items():
        if rk in used:
            continue
        if rk in prev_rks:
            eng.out.append(_ch("drop_table", _get(node, "unique_id"), rk,
                               "drop table %s" % rk))
        else:
            unmanaged.append(rk)

    changes = sorted(
        eng.out,
        key=lambda c: (c.relation_key, _KIND_INDEX[c.kind],
                       c.column or c.constraint or ""),
    )
    return ChangeSet(changes=changes, unmanaged=sorted(unmanaged),
                     warnings=eng.warnings)


class _Engine:
    def __init__(self, mt, ts, manifest, dialect, modes, previous):
        self.mt = mt
        self.ts = ts
        self.manifest = manifest
        self.dialect = dialect
        self.modes = modes
        self.previous = previous
        self.caps = _get(dialect, "capabilities")
        self.name = _get(dialect, "name")
        self.read = _sqlglot_dialect(self.name)
        self.out = []
        self.warnings = []
        self._rk_cache = {}

    def rel(self, node):
        return self.mt.relation_key(node)

    def ref_rk(self, ref_uid):
        if ref_uid not in self._rk_cache:
            node = (_get(self.manifest, "nodes") or {}).get(ref_uid)
            self._rk_cache[ref_uid] = str(self.rel(node)).lower()
        return self._rk_cache[ref_uid]

    # -- per entity ---------------------------------------------------------

    def compare(self, entity, cat, prev, uid, rk):
        caps = self.caps
        if _get(caps, "comments"):
            d = _get(entity, "description") or ""
            c = _get(cat, "description") or ""
            if d != c:
                self.out.append(_ch("alter_table_comment", uid, rk,
                                    "change comment of %s" % rk,
                                    detail={"from": c, "to": d}))

        pkey = _get(self.dialect, "variant") if self.name == "tsql" else self.name
        if prev is not None and \
                (_get(prev, "physical") or {}).get(pkey) != \
                (_get(entity, "physical") or {}).get(pkey):
            self.out.append(_ch("rebuild_table", uid, rk,
                                "rebuild table %s: physical options changed" % rk,
                                detail={"reason": "physical options changed"}))
        else:
            self.columns(entity, cat, uid, rk)
            self.constraints(entity, cat, prev, uid, rk)

        if _get(caps, "indexes"):
            self.indexes(entity, cat, uid, rk)
        self.grants(entity, prev, uid, rk)

    # -- columns ------------------------------------------------------------

    def columns(self, entity, cat, uid, rk):
        cat_cols = {}
        for cc in _get(cat, "columns") or []:
            cat_cols.setdefault(str(_get(cc, "name")).lower(), cc)
        pairs = []
        unmatched = []
        for dc in _get(entity, "columns") or []:
            cc = cat_cols.pop(str(_get(dc, "name")).lower(), None)
            if cc is None:
                unmatched.append(dc)
            else:
                pairs.append((dc, cc))
        for dc in unmatched:
            name = _get(dc, "name")
            rf = _get(dc, "renamed_from")
            cc = cat_cols.pop(str(rf).lower(), None) if rf else None
            if cc is None:
                req = (not _get(dc, "nullable")) and _get(dc, "default") is None
                self.out.append(_ch("add_column", uid, rk,
                                    "add column %s.%s" % (rk, name),
                                    column=name,
                                    detail={"requires_empty_table": req}))
            else:
                old = _get(cc, "name")
                self.out.append(_ch("rename_column", uid, rk,
                                    "rename column %s.%s to %s" % (rk, old, name),
                                    column=name,
                                    detail={"from": old, "to": name}))
                pairs.append((dc, cc))
        for cc in cat_cols.values():
            name = _get(cc, "name")
            self.out.append(_ch("drop_column", uid, rk,
                                "drop column %s.%s" % (rk, name), column=name))
        for dc, cc in pairs:
            self.column(dc, cc, uid, rk)

    def column(self, dc, cc, uid, rk):
        d = self.dialect
        name = _get(dc, "name")
        to_type = d.normalize_physical(d.render_type(_get(dc, "type")))
        phys = _get(_get(cc, "meta") or {}, "physical_type")
        if phys is not None:
            from_type = d.normalize_physical(phys)
        else:
            from_type = d.normalize_physical(d.render_type(_get(cc, "type")))
        if to_type != from_type:
            try:
                change = self.ts.classify_change(self.ts.parse_type(_get(cc, "type")),
                                                 self.ts.parse_type(_get(dc, "type")))
            except ValueError:
                change = "incompatible"
            if change != "identical":
                self.out.append(_ch(
                    "alter_column_type", uid, rk,
                    "%s %s.%s from %s to %s" % (_TYPE_VERBS[change], rk, name,
                                                from_type, to_type),
                    classification="safe" if change == "widening" else "destructive",
                    column=name,
                    detail={"from_type": from_type, "to_type": to_type,
                            "change": change},
                ))

        d_null = bool(_get(dc, "nullable"))
        if d_null != bool(_get(cc, "nullable")):
            msg = ("drop not null on %s.%s" if d_null else "set not null on %s.%s") % (rk, name)
            self.out.append(_ch("alter_column_nullable", uid, rk, msg, column=name,
                                detail={"nullable": d_null}))

        d_ident = bool(_get(dc, "identity"))
        c_ident = bool(_get(cc, "identity"))
        if not (d_ident or c_ident):
            raw = _get(dc, "default")
            desired = None if raw is None else d.normalize_default(d.render_default(str(raw)))
            current = _get(cc, "default")
            if _cmp_default(desired) != _cmp_default(current):
                self.out.append(_ch("alter_column_default", uid, rk,
                                    "change default of %s.%s from %s to %s"
                                    % (rk, name, current, desired),
                                    column=name,
                                    detail={"from": current, "to": desired}))

        if _get(self.caps, "comments"):
            dd = _get(dc, "description") or ""
            cd = _get(cc, "description") or ""
            if dd != cd:
                self.out.append(_ch("alter_column_comment", uid, rk,
                                    "change comment of %s.%s" % (rk, name),
                                    column=name, detail={"from": cd, "to": dd}))

        if d_ident != c_ident:
            self.warnings.append("cannot change identity of %s.%s" % (rk, name))

    # -- constraints --------------------------------------------------------

    def constraints(self, entity, cat, prev, uid, rk):
        emode = self.modes.get(uid) or {}
        keep_test = not _get(self.caps, "drop_constraint")
        kept = set()
        to_validate = []

        def add(kind, k, mode):
            name = _get(k, "name")
            self.out.append(_ch("add_constraint", uid, rk,
                                "add %s %s on %s" % (kind, name, rk),
                                constraint=name, constraint_kind=kind,
                                detail={"mode": mode}))

        def handle(kind, k, cands, pred):
            mode = emode.get(_get(k, "name"))
            if mode in _DECLARED:
                found = _match(cands, kept, pred)
                if found is None:
                    add(kind, k, mode)
                else:
                    kept.add(id(found))
                    if mode == "native" and kind == "foreign_key":
                        to_validate.append((kind, k, found))
            elif keep_test:
                found = _match(cands, kept, pred)
                if found is not None:
                    kept.add(id(found))

        cat_pk = _get(cat, "primary_key")
        pk_cands = [cat_pk] if cat_pk is not None else []
        pk = _get(entity, "primary_key")
        if pk is not None:
            cols = _lower_list(_get(pk, "columns"))
            handle("primary_key", pk, pk_cands,
                   lambda c: _lower_list(_get(c, "columns")) == cols)

        cat_uks = list(_get(cat, "unique_keys") or [])
        for uk in _get(entity, "unique_keys") or []:
            cols = _lower_list(_get(uk, "columns"))
            handle("unique", uk, cat_uks,
                   lambda c, cols=cols: _lower_list(_get(c, "columns")) == cols)

        cat_fks = list(_get(cat, "foreign_keys") or [])
        for fk in _get(entity, "foreign_keys") or []:
            cols = _lower_list(_get(fk, "columns"))
            rcols = _lower_list(_get(fk, "referenced_columns"))
            ref = self.ref_rk(_get(fk, "ref_unique_id"))

            def pred(c, cols=cols, rcols=rcols, ref=ref):
                return (_lower_list(_get(c, "columns")) == cols
                        and str(_get(c, "ref_unique_id"))[len("table."):].lower() == ref
                        and _lower_list(_get(c, "referenced_columns")) == rcols)
            handle("foreign_key", fk, cat_fks, pred)

        # checks
        by_name = bool(_get(self.caps, "constraint_names"))
        desired_checks = list(_get(entity, "checks") or []) + \
            list(self.dialect.accepted_value_checks(entity))
        prev_checks = {}
        if prev is not None:
            for pc in list(_get(prev, "checks") or []) + \
                    list(self.dialect.accepted_value_checks(prev)):
                prev_checks[str(_get(pc, "name")).lower()] = _get(pc, "expression")
        cat_checks = list(_get(cat, "checks") or [])
        for k in desired_checks:
            name = _get(k, "name")
            expr = _get(k, "expression")
            if by_name:
                lname = str(name).lower()

                def pred(c, lname=lname):
                    return str(_get(c, "name")).lower() == lname
            else:
                def pred(c, expr=expr):
                    return _equivalent(expr, _get(c, "expression"), self.read)
            mode = emode.get(name)
            if mode in _DECLARED:
                found = _match(cat_checks, kept, pred)
                if found is not None and by_name:
                    pexpr = prev_checks.get(str(name).lower())
                    if pexpr is not None and not _equivalent(expr, pexpr, self.read):
                        found = None
                if found is None:
                    self.out.append(_ch("add_constraint", uid, rk,
                                        "add check %s on %s: %s" % (name, rk, expr),
                                        constraint=name, constraint_kind="check",
                                        detail={"mode": mode, "expression": expr}))
                else:
                    kept.add(id(found))
                    if mode == "native":
                        to_validate.append(("check", k, found))
            elif keep_test:
                found = _match(cat_checks, kept, pred)
                if found is not None:
                    kept.add(id(found))

        # drops
        for kind, cands in (("primary_key", pk_cands), ("unique", cat_uks),
                            ("foreign_key", cat_fks)):
            for c in cands:
                if id(c) in kept:
                    continue
                cname = _get(c, "name")
                self.out.append(_ch("drop_constraint", uid, rk,
                                    "drop %s %s on %s" % (kind, cname, rk),
                                    constraint=cname, constraint_kind=kind,
                                    detail={"name": cname}))
        for c in cat_checks:
            if id(c) in kept:
                continue
            cname = _get(c, "name")
            cexpr = _get(c, "expression")
            self.out.append(_ch("drop_constraint", uid, rk,
                                "drop check %s on %s: %s" % (cname, rk, cexpr),
                                constraint=cname, constraint_kind="check",
                                detail={"name": cname, "expression": cexpr}))

        # validations
        unvalidated = set(_lower_list(_get(_get(cat, "meta") or {},
                                           "unvalidated_constraints")))
        for kind, k, c in to_validate:
            cname = _get(c, "name")
            if str(cname).lower() in unvalidated:
                self.out.append(_ch("validate_constraint", uid, rk,
                                    "validate %s %s on %s" % (kind, cname, rk),
                                    constraint=_get(k, "name"), constraint_kind=kind,
                                    detail={"name": cname}))

    # -- indexes ------------------------------------------------------------

    def indexes(self, entity, cat, uid, rk):
        cat_ix = {}
        for ci in _get(cat, "indexes") or []:
            cat_ix[str(_get(ci, "name")).lower()] = ci
        desired = set()
        for di in _get(entity, "indexes") or []:
            name = _get(di, "name")
            lname = str(name).lower()
            desired.add(lname)
            ci = cat_ix.get(lname)
            if ci is not None and \
                    _lower_list(_get(ci, "columns")) == _lower_list(_get(di, "columns")):
                continue
            if ci is not None:
                cname = _get(ci, "name")
                self.out.append(_ch("drop_index", uid, rk,
                                    "drop index %s on %s" % (cname, rk),
                                    constraint=cname, detail={"name": cname}))
            self.out.append(_ch("add_index", uid, rk,
                                "add index %s on %s" % (name, rk),
                                constraint=name))
        for lname, ci in cat_ix.items():
            if lname in desired:
                continue
            cname = _get(ci, "name")
            self.out.append(_ch("drop_index", uid, rk,
                                "drop index %s on %s" % (cname, rk),
                                constraint=cname, detail={"name": cname}))

    # -- grants -------------------------------------------------------------

    def grants(self, entity, prev, uid, rk):
        if not _get(self.caps, "grants"):
            return
        desired = _grant_pairs(entity)
        old = _grant_pairs(prev) if prev is not None else set()
        for priv, role in sorted(desired - old):
            self.out.append(_ch("grant", uid, rk,
                                "grant %s on %s to %s" % (priv, rk, role),
                                detail={"privilege": priv, "role": role}))
        for priv, role in sorted(old - desired):
            self.out.append(_ch("revoke", uid, rk,
                                "revoke %s on %s from %s" % (priv, rk, role),
                                detail={"privilege": priv, "role": role}))
