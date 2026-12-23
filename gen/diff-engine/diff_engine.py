"""Diff engine: compares a desired manifest with a target's catalog."""

import copy
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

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
_RANK = {k: i for i, k in enumerate(KIND_ORDER)}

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

AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}


@dataclass
class Change:
    kind: str
    unique_id: Optional[str]
    relation_key: str
    classification: str
    column: Optional[str] = None
    constraint: Optional[str] = None
    constraint_kind: Optional[str] = None
    detail: dict = field(default_factory=dict)
    message: str = ""


@dataclass
class ChangeSet:
    changes: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------- loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            raise ImportError("no 'gen' directory above " + __file__)
        d = parent
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg)
    path = pkg if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(pkg)] if is_pkg else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _cols(lst):
    return [str(x).lower() for x in (lst or [])]


def _dnorm(v):
    return None if v is None else str(v).strip().lower()


_DIALECTS = {}


def _read_dialect(name):
    if name not in _DIALECTS:
        try:
            Dialect.get_or_raise(name)
            _DIALECTS[name] = name
        except Exception:
            _DIALECTS[name] = None
    return _DIALECTS[name]


def _unparen(node):
    while isinstance(node, exp.Paren):
        node = node.this
    p = node.find(exp.Paren)
    while p is not None:
        p.replace(p.this)
        p = node.find(exp.Paren)
    return node


_PARSED = {}


def _parsed(text, read):
    key = (text, read)
    if key not in _PARSED:
        try:
            tree = _unparen(sqlglot.parse_one(text, read=read))
            for ident in list(tree.find_all(exp.Identifier)):
                ident.set("this", ident.name.lower())
                ident.set("quoted", False)
        except Exception:
            tree = None
        _PARSED[key] = tree
    return _PARSED[key]


def _encloses(s):
    depth = 0
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(s) - 1
    return False


def _text_norm(text):
    out = []
    in_str = False
    for ch in text or "":
        if ch == "'":
            in_str = not in_str
        if ch == '"' and not in_str:
            continue
        out.append(ch)
    s = "".join("".join(out).lower().split())
    if s.startswith("(") and _encloses(s):
        s = s[1:-1]
    return s


def _equivalent(a, b, read):
    ta = _parsed(a, read)
    tb = _parsed(b, read)
    if ta is None or tb is None:
        return _text_norm(a) == _text_norm(b)
    return ta == tb


def _literal(v):
    if isinstance(v, exp.Boolean):
        return ("b", bool(v.this))
    neg = isinstance(v, exp.Neg)
    if neg:
        v = v.this
    if not isinstance(v, exp.Literal) or (neg and v.is_string):
        return None
    if v.is_string:
        return ("s", v.this)
    n = Decimal(v.this)
    return ("n", -n if neg else n)


def _in_list(text, read):
    t = _parsed(text, read)
    if not isinstance(t, exp.In) or not isinstance(t.this, exp.Column) or not t.expressions:
        return None
    values = set()
    for v in t.expressions:
        val = _literal(v)
        if val is None:
            return None
        values.add(val)
    return t.this.name.lower(), values


def _pairs(node):
    out = []
    for g in _g(node, "grants") or []:
        for role in _g(g, "to") or []:
            p = (_g(g, "privilege"), role)
            if p not in out:
                out.append(p)
    return out


# ---------------------------------------------------------------- differ


class _Differ:
    def __init__(self, manifest, dialect, modes, mt, ts):
        self.manifest = manifest
        self.dialect = dialect
        self.modes = modes
        self.mt = mt
        self.ts = ts
        self.caps = _g(dialect, "capabilities")
        self.name = _g(dialect, "name")
        self.read = _read_dialect(self.name)
        self.maxlen = _g(self.caps, "max_identifier_length")
        self.changes = []
        self.warnings = []

    def nk(self, name):
        return (name or "")[: self.maxlen].lower()

    def add(self, kind, uid, rk, message, column=None, constraint=None,
            ckind=None, detail=None, classification=None):
        self.changes.append(Change(
            kind=kind, unique_id=uid, relation_key=rk,
            classification=classification or _CLASS[kind],
            column=column, constraint=constraint, constraint_kind=ckind,
            detail=detail if detail is not None else {}, message=message))

    # -- grants (R-DIFF-010)
    def grants(self, ent, prev, uid, rk):
        if not _g(self.caps, "grants"):
            return
        want = _pairs(ent)
        have = _pairs(prev)
        for p, r in want:
            if (p, r) not in have:
                self.add("grant", uid, rk, f"grant {p} on {rk} to {r}",
                         detail={"privilege": p, "role": r})
        for p, r in have:
            if (p, r) not in want:
                self.add("revoke", uid, rk, f"revoke {p} on {rk} from {r}",
                         detail={"privilege": p, "role": r})

    # -- columns (R-DIFF-003/004/005)
    def columns(self, ent, cnode, uid, rk):
        comments = _g(self.caps, "comments")
        cat_cols = list(_g(cnode, "columns") or [])
        by_name = {}
        for c in cat_cols:
            by_name.setdefault(str(_g(c, "name")).lower(), c)
        used = set()
        pairs = []
        pending = []
        for d in _g(ent, "columns") or []:
            key = str(_g(d, "name")).lower()
            c = by_name.get(key)
            if c is not None:
                used.add(key)
                pairs.append((d, c))
            else:
                pending.append(d)
        for d in pending:
            dname = _g(d, "name")
            rf = _g(d, "renamed_from")
            key = (rf or "").lower()
            c = None if key in used else by_name.get(key)
            if c is not None:
                used.add(key)
                self.add("rename_column", uid, rk,
                         f"rename column {rk}.{rf} to {dname}", column=dname,
                         detail={"from": rf, "to": dname})
                pairs.append((d, c))
                continue
            req = (not _g(d, "nullable")) and _g(d, "default") is None
            self.add("add_column", uid, rk, f"add column {rk}.{dname}", column=dname,
                     detail={"requires_empty_table": req})
            desc = _g(d, "description")
            if comments and desc:
                self.add("alter_column_comment", uid, rk,
                         f"change comment of column {rk}.{dname}", column=dname,
                         detail={"from": "", "to": desc})
        for c in cat_cols:
            cname = _g(c, "name")
            if str(cname).lower() not in used:
                self.add("drop_column", uid, rk, f"drop column {rk}.{cname}", column=cname)
        for d, c in pairs:
            self.column_pair(d, c, uid, rk, comments)

    def column_pair(self, d, c, uid, rk, comments):
        dialect = self.dialect
        col = _g(d, "name")
        want = dialect.normalize_physical(dialect.render_type(_g(d, "type")))
        phys = _g(c, "meta").get("physical_type")
        if phys is not None:
            have = dialect.normalize_physical(phys)
        else:
            have = dialect.normalize_physical(dialect.render_type(_g(c, "type")))
        if want != have:
            try:
                old = self.ts.parse_type(_g(c, "type"))
            except ValueError:
                change = "incompatible"
            else:
                change = self.ts.classify_change(old, self.ts.parse_type(_g(d, "type")))
            if change != "identical":
                if change == "widening":
                    msg = f"widen {rk}.{col} from {have} to {want}"
                else:
                    msg = f"change type of {rk}.{col} from {have} to {want} ({change})"
                self.add("alter_column_type", uid, rk, msg, column=col,
                         detail={"from_type": have, "to_type": want, "change": change},
                         classification="safe" if change == "widening" else "destructive")
        dn = _g(d, "nullable")
        if dn != _g(c, "nullable"):
            word = "nullable" if dn else "not null"
            self.add("alter_column_nullable", uid, rk, f"make {rk}.{col} {word}",
                     column=col, detail={"nullable": dn})
        did = bool(_g(d, "identity"))
        if did != bool(_g(c, "identity")):
            self.warnings.append(f"cannot change identity of {rk}.{col}")
        elif not did:
            dd = _g(d, "default")
            wdef = None if dd is None else dialect.normalize_default(dialect.render_default(dd))
            hdef = _g(c, "default")
            if _dnorm(wdef) != _dnorm(hdef):
                self.add("alter_column_default", uid, rk,
                         f"change default of {rk}.{col} from {hdef} to {wdef}",
                         column=col, detail={"from": hdef, "to": wdef})
        if comments:
            wd = _g(d, "description") or ""
            hd = _g(c, "description") or ""
            if wd != hd:
                self.add("alter_column_comment", uid, rk,
                         f"change comment of column {rk}.{col}", column=col,
                         detail={"from": hd, "to": wd})

    # -- constraints (R-DIFF-006/007/008/013/014/015)
    def ref_key(self, fk):
        return self.mt.relation_key(_g(self.manifest, "nodes")[_g(fk, "ref_unique_id")])

    def same(self, kind, dk, ck):
        if kind == "check":
            if _g(self.caps, "constraint_names"):
                return self.nk(_g(dk, "name")) == self.nk(_g(ck, "name"))
            return _equivalent(_g(dk, "expression"), _g(ck, "expression"), self.read)
        if _cols(_g(dk, "columns")) != _cols(_g(ck, "columns")):
            return False
        if kind != "foreign_key":
            return True
        cref = str(_g(ck, "ref_unique_id")).removeprefix("table.")
        return (self.ref_key(dk).lower() == cref.lower()
                and _cols(_g(dk, "referenced_columns")) == _cols(_g(ck, "referenced_columns")))

    def constraints(self, ent, cnode, prev, uid, rk):
        dialect = self.dialect
        emodes = self.modes.get(uid, {})
        desired = []
        pk = _g(ent, "primary_key")
        if pk is not None:
            desired.append(("primary_key", pk))
        desired += [("unique", k) for k in _g(ent, "unique_keys") or []]
        desired += [("foreign_key", k) for k in _g(ent, "foreign_keys") or []]
        checks = list(_g(ent, "checks") or []) + list(dialect.accepted_value_checks(ent))
        desired += [("check", k) for k in checks]
        entries = [(kind, k, emodes.get(_g(k, "name"))) for kind, k in desired]
        declared = [e for e in entries if e[2] in ("native", "informational")]
        tests = [e for e in entries if e[2] == "test"]

        cat = []
        cpk = _g(cnode, "primary_key")
        if cpk is not None:
            cat.append(("primary_key", cpk))
        cat += [("unique", k) for k in _g(cnode, "unique_keys") or []]
        cat += [("foreign_key", k) for k in _g(cnode, "foreign_keys") or []]
        cat += [("check", k) for k in _g(cnode, "checks") or []]

        prev_checks = {}
        if prev is not None:
            pchecks = list(_g(prev, "checks") or []) + list(dialect.accepted_value_checks(prev))
            for k in pchecks:
                prev_checks.setdefault(self.nk(_g(k, "name")), _g(k, "expression"))

        names = _g(self.caps, "constraint_names")
        owner = [None] * len(cat)
        unmatched = []
        for e in declared + tests:
            kind, dk, mode = e
            j = None
            changed = False
            if kind == "check" and names and mode != "test":
                key = self.nk(_g(dk, "name"))
                changed = key in prev_checks and not _equivalent(
                    prev_checks[key], _g(dk, "expression"), self.read)
            if not changed:
                for i, (ck_kind, ck) in enumerate(cat):
                    if owner[i] is None and ck_kind == kind and self.same(kind, dk, ck):
                        j = i
                        break
            if j is not None:
                owner[j] = e
            elif mode != "test":
                unmatched.append(e)

        meta = _g(cnode, "meta")
        unvalidated = {str(n).lower() for n in meta.get("unvalidated_constraints", [])}
        keep_fk_drop = not _g(self.caps, "drop_constraint")
        check_drops = []
        for i, (ck_kind, ck) in enumerate(cat):
            e = owner[i]
            cname = _g(ck, "name")
            if e is not None and e[2] != "test":
                if e[2] == "native" and e[0] in ("check", "foreign_key") \
                        and str(cname).lower() in unvalidated:
                    self.add("validate_constraint", uid, rk,
                             f"validate {e[0]} {cname} on {rk}",
                             constraint=_g(e[1], "name"), ckind=e[0],
                             detail={"name": cname})
                continue
            if e is not None and keep_fk_drop and ck_kind != "foreign_key":
                self.warnings.append(
                    f"keeping {ck_kind} {cname} on {rk}: the model sets its enforcement "
                    f"to test, but {self.name} can't drop it without rebuilding the "
                    f"table, so the database still enforces it")
                continue
            detail = {"name": cname}
            msg = f"drop {ck_kind} {cname} on {rk}"
            if ck_kind == "check":
                cexpr = _g(ck, "expression")
                detail["expression"] = cexpr
                msg += f": {cexpr}"
                check_drops.append((cname, cexpr))
            self.add("drop_constraint", uid, rk, msg, constraint=cname,
                     ckind=ck_kind, detail=detail)

        check_drops.sort(key=lambda x: x[0])
        for kind, dk, mode in unmatched:
            dname = _g(dk, "name")
            detail = {"mode": mode}
            msg = f"add {kind} {dname} on {rk}"
            if kind == "check":
                expr = _g(dk, "expression")
                detail["expression"] = expr
                msg += f": {expr}"
                if mode == "native":
                    w = self.widens(expr, check_drops, unvalidated)
                    if w is not None:
                        detail["widens"] = w
            self.add("add_constraint", uid, rk, msg, constraint=dname,
                     ckind=kind, detail=detail)

    def widens(self, expr, check_drops, unvalidated):
        new = _in_list(expr, self.read)
        if new is None:
            return None
        for cname, cexpr in check_drops:
            if str(cname).lower() in unvalidated:
                continue
            old = _in_list(cexpr, self.read)
            if old is not None and old[0] == new[0] and old[1] <= new[1]:
                return cname
        return None

    # -- indexes (R-DIFF-009/016)
    def indexes(self, ent, cnode, uid, rk):
        if not _g(self.caps, "indexes"):
            return
        cat_idx = {}
        for ci in _g(cnode, "indexes") or []:
            cat_idx.setdefault(self.nk(_g(ci, "name")), ci)
        want = set()
        for di in _g(ent, "indexes") or []:
            dname = _g(di, "name")
            key = self.nk(dname)
            want.add(key)
            ci = cat_idx.get(key)
            if ci is not None and _cols(_g(ci, "columns")) == _cols(_g(di, "columns")):
                continue
            if ci is not None:
                self.drop_index(ci, uid, rk)
            self.add("add_index", uid, rk, f"add index {dname} on {rk}", constraint=dname)
        for key, ci in cat_idx.items():
            if key not in want:
                self.drop_index(ci, uid, rk)

    def drop_index(self, ci, uid, rk):
        cname = _g(ci, "name")
        self.add("drop_index", uid, rk, f"drop index {cname} on {rk}",
                 constraint=cname, detail={"name": cname})


# ---------------------------------------------------------------- entry point


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    ts = _load(repo_root, "type-system", "type_system")
    rk_of = mt.relation_key
    dif = _Differ(manifest, dialect, modes, mt, ts)

    cat_by_key = {}
    for cnode in _g(catalog, "nodes").values():
        if str(_g(cnode, "name")).lower() in AUDIT_TABLES:
            continue
        cat_by_key[rk_of(cnode)] = cnode

    prev_nodes = _g(previous, "nodes") if previous is not None else {}
    prev_keys = {rk_of(n) for n in prev_nodes.values()
                 if _g(n, "resource_type") == "entity"}

    name = _g(dialect, "name")
    phys_key = _g(dialect, "variant") if name == "tsql" else name

    matched = set()
    for ent in _g(manifest, "nodes").values():
        if _g(ent, "resource_type") != "entity":
            continue
        uid = _g(ent, "unique_id")
        rk = rk_of(ent)
        prev = prev_nodes.get(uid)
        ckey = rk
        cnode = cat_by_key.get(rk)
        renamed_from = _g(ent, "renamed_from")
        if cnode is None and renamed_from:
            renamed = copy.copy(ent)
            setattr(renamed, "name", renamed_from)
            ckey = rk_of(renamed)
            cnode = cat_by_key.get(ckey)
            if cnode is not None:
                new_name = _g(ent, "name")
                dif.add("rename_table", uid, rk, f"rename table {ckey} to {rk}",
                        detail={"from": renamed_from, "to": new_name})
        if cnode is None:
            dif.add("create_table", uid, rk, f"create table {rk}")
            dif.grants(ent, prev, uid, rk)
            continue
        matched.add(ckey)
        dif.grants(ent, prev, uid, rk)

        if prev is not None:
            want_opts = (_g(ent, "physical") or {}).get(phys_key) or {}
            have_opts = (_g(prev, "physical") or {}).get(phys_key) or {}
            if want_opts != have_opts:
                dif.add("rebuild_table", uid, rk,
                        f"rebuild table {rk}: physical options changed",
                        detail={"reason": "physical options changed"})
                continue

        if _g(dif.caps, "comments"):
            wd = _g(ent, "description") or ""
            hd = _g(cnode, "description") or ""
            if wd != hd:
                dif.add("alter_table_comment", uid, rk, f"change comment of table {rk}",
                        detail={"from": hd, "to": wd})
        dif.columns(ent, cnode, uid, rk)
        dif.constraints(ent, cnode, prev, uid, rk)
        dif.indexes(ent, cnode, uid, rk)

    unmanaged = []
    for key, cnode in cat_by_key.items():
        if key in matched:
            continue
        if key in prev_keys:
            dif.add("drop_table", _g(cnode, "unique_id"), key, f"drop table {key}")
        else:
            unmanaged.append(key)

    dif.changes.sort(key=lambda c: (c.relation_key, _RANK[c.kind],
                                    c.column or c.constraint or ""))
    return ChangeSet(changes=dif.changes, unmanaged=sorted(unmanaged),
                     warnings=dif.warnings)
