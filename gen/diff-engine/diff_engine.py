"""Diff engine: compares a desired manifest with a catalog and lists classified changes."""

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
_RANK = {k: i for i, k in enumerate(KIND_ORDER)}

_AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}


@dataclass
class Change:
    kind: str
    unique_id: Optional[str]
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
# helpers


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _low(s):
    return (s or "").lower()


def _lows(items):
    return [_low(x) for x in (items or [])]


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, modname, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None:
        ef = getattr(existing, "__file__", None)
        if ef and os.path.realpath(ef) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _sqlglot_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _norm_tree(t):
    while t.find(exp.Paren) is not None:
        t = t.transform(lambda n: n.this if isinstance(n, exp.Paren) else n)
    return t.transform(
        lambda n: exp.Identifier(this=n.name.lower(), quoted=False)
        if isinstance(n, exp.Identifier)
        else n
    )


def _norm_text(s):
    out = []
    in_str = False
    for ch in s or "":
        if ch == "'":
            in_str = not in_str
        elif ch == '"' and not in_str:
            continue
        out.append(ch)
    t = "".join("".join(out).lower().split())
    if t.startswith("(") and t.endswith(")"):
        t = t[1:-1]
    return t


def _norm_default(v):
    return None if v is None else str(v).strip().lower()


def _grant_pairs(node):
    pairs = set()
    for g in _g(node, "grants") or []:
        for role in _g(g, "to") or []:
            pairs.add((_g(g, "privilege"), role))
    return pairs


# ---------------------------------------------------------------------------


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, mt, ts):
        self.nodes = _g(manifest, "nodes") or {}
        self.catalog_nodes = _g(catalog, "nodes") or {}
        self.dialect = dialect
        self.caps = _g(dialect, "capabilities")
        self.modes = modes or {}
        self.relation_key = mt.relation_key
        self.parse_type = ts.parse_type
        self.classify_change = ts.classify_change
        self.sgd = _sqlglot_dialect(_g(dialect, "name"))
        prev_nodes = _g(previous, "nodes") or {}
        self.prev = {
            uid: n
            for uid, n in prev_nodes.items()
            if _g(n, "resource_type") == "entity"
        }
        self.changes = []
        self.warnings = []
        name = _g(dialect, "name")
        self.phys_key = _g(dialect, "variant") if name == "tsql" else name

    def rk(self, node):
        return self.relation_key(node)

    def add(self, kind, uid, rk, cls, message, column=None, constraint=None,
            ckind=None, detail=None):
        self.changes.append(Change(
            kind=kind, unique_id=uid, relation_key=rk, classification=cls,
            column=column, constraint=constraint, constraint_kind=ckind,
            detail=detail if detail is not None else {}, message=message,
        ))

    # -- equivalence -------------------------------------------------------

    def equiv(self, a, b):
        try:
            ta = sqlglot.parse_one(a, read=self.sgd)
            tb = sqlglot.parse_one(b, read=self.sgd)
        except Exception:
            return _norm_text(a) == _norm_text(b)
        return _norm_tree(ta) == _norm_tree(tb)

    # -- main --------------------------------------------------------------

    def run(self):
        cat_by_key = {}
        for n in self.catalog_nodes.values():
            if _low(_g(n, "name")) in _AUDIT_TABLES:
                continue
            cat_by_key[self.rk(n).lower()] = n

        matched = set()
        entities = [n for n in self.nodes.values()
                    if _g(n, "resource_type") == "entity"]
        entities.sort(key=self.rk)
        for e in entities:
            rk = self.rk(e)
            uid = _g(e, "unique_id")
            prev = self.prev.get(uid)
            key = rk.lower()
            cat = cat_by_key.get(key)
            renamed_from = _g(e, "renamed_from")
            if cat is None and renamed_from:
                renamed = copy.copy(e)
                renamed.name = renamed_from
                old_rk = self.rk(renamed)
                cat = cat_by_key.get(old_rk.lower())
                if cat is not None:
                    key = old_rk.lower()
                    self.add("rename_table", uid, rk, "safe",
                             "rename table %s to %s" % (old_rk, rk),
                             detail={"from": renamed_from, "to": _g(e, "name")})
            if cat is None:
                self.add("create_table", uid, rk, "additive",
                         "create table %s" % rk)
                self.grants(e, uid, rk, prev)
                continue
            matched.add(key)

            if prev is not None:
                want = (_g(e, "physical") or {}).get(self.phys_key) or {}
                had = (_g(prev, "physical") or {}).get(self.phys_key) or {}
                if want != had:
                    self.add("rebuild_table", uid, rk, "destructive",
                             "rebuild table %s: physical options changed" % rk,
                             detail={"reason": "physical options changed"})
                    self.grants(e, uid, rk, prev)
                    continue

            if _g(self.caps, "comments"):
                dd = _g(e, "description") or ""
                cd = _g(cat, "description") or ""
                if dd != cd:
                    self.add("alter_table_comment", uid, rk, "safe",
                             "change comment of %s" % rk,
                             detail={"from": cd, "to": dd})
            self.columns(e, cat, uid, rk)
            self.constraints(e, cat, uid, rk, prev)
            if _g(self.caps, "indexes"):
                self.indexes(e, cat, uid, rk)
            self.grants(e, uid, rk, prev)

        prev_keys = {self.rk(n).lower() for n in self.prev.values()}
        unmanaged = []
        for key, n in cat_by_key.items():
            if key in matched:
                continue
            crk = self.rk(n)
            if key in prev_keys:
                self.add("drop_table", _g(n, "unique_id"), crk, "destructive",
                         "drop table %s" % crk)
            else:
                unmanaged.append(crk)

        self.changes.sort(key=lambda c: (
            c.relation_key, _RANK[c.kind], c.column or c.constraint or ""))
        return ChangeSet(changes=self.changes, unmanaged=sorted(unmanaged),
                         warnings=self.warnings)

    # -- columns -----------------------------------------------------------

    def columns(self, e, cat, uid, rk):
        cat_cols = list(_g(cat, "columns") or [])
        by_name = {}
        for c in cat_cols:
            by_name.setdefault(_low(_g(c, "name")), c)
        used = set()
        pairs = []
        pending = []
        for d in _g(e, "columns") or []:
            c = by_name.get(_low(_g(d, "name")))
            if c is not None:
                used.add(id(c))
                pairs.append((d, c))
            else:
                pending.append(d)
        for d in pending:
            name = _g(d, "name")
            c = by_name.get(_low(_g(d, "renamed_from")))
            if c is not None and id(c) not in used:
                used.add(id(c))
                pairs.append((d, c))
                old = _g(d, "renamed_from")
                self.add("rename_column", uid, rk, "safe",
                         "rename column %s.%s to %s" % (rk, old, name),
                         column=name, detail={"from": old, "to": name})
            else:
                req = (not _g(d, "nullable")) and _g(d, "default") is None
                self.add("add_column", uid, rk, "additive",
                         "add column %s.%s" % (rk, name), column=name,
                         detail={"requires_empty_table": req})
        for c in cat_cols:
            if id(c) not in used:
                name = _g(c, "name")
                self.add("drop_column", uid, rk, "destructive",
                         "drop column %s.%s" % (rk, name), column=name)
        for d, c in pairs:
            self.compare_column(d, c, uid, rk)

    def compare_column(self, d, c, uid, rk):
        dialect = self.dialect
        name = _g(d, "name")
        dp = dialect.normalize_physical(dialect.render_type(_g(d, "type")))
        pt = (_g(c, "meta") or {}).get("physical_type")
        if pt is not None:
            cp = dialect.normalize_physical(pt)
        else:
            cp = dialect.normalize_physical(dialect.render_type(_g(c, "type")))
        if dp != cp:
            try:
                change = self.classify_change(self.parse_type(_g(c, "type")),
                                              self.parse_type(_g(d, "type")))
            except ValueError:
                change = "incompatible"
            if change != "identical":
                verb = {"widening": "widen", "narrowing": "narrow"}.get(
                    change, "change type of")
                self.add("alter_column_type", uid, rk,
                         "safe" if change == "widening" else "destructive",
                         "%s %s.%s from %s to %s" % (verb, rk, name, cp, dp),
                         column=name,
                         detail={"from_type": cp, "to_type": dp, "change": change})

        dn = bool(_g(d, "nullable"))
        if dn != bool(_g(c, "nullable")):
            self.add("alter_column_nullable", uid, rk, "safe",
                     "make %s.%s %s" % (rk, name, "nullable" if dn else "not null"),
                     column=name, detail={"nullable": dn})

        di = bool(_g(d, "identity"))
        ci = bool(_g(c, "identity"))
        if not di and not ci:
            raw = _g(d, "default")
            dd = None if raw is None else dialect.normalize_default(
                dialect.render_default(str(raw)))
            cd = _g(c, "default")
            if _norm_default(dd) != _norm_default(cd):
                self.add("alter_column_default", uid, rk, "safe",
                         "change default of %s.%s from %s to %s" % (rk, name, cd, dd),
                         column=name, detail={"from": cd, "to": dd})
        if di != ci:
            self.warnings.append("cannot change identity of %s.%s" % (rk, name))

        if _g(self.caps, "comments"):
            ddesc = _g(d, "description") or ""
            cdesc = _g(c, "description") or ""
            if ddesc != cdesc:
                self.add("alter_column_comment", uid, rk, "safe",
                         "change comment of %s.%s" % (rk, name), column=name,
                         detail={"from": cdesc, "to": ddesc})

    # -- constraints -------------------------------------------------------

    def _checks_of(self, node):
        return list(_g(node, "checks") or []) + list(
            self.dialect.accepted_value_checks(node) or [])

    def same(self, kind, k, c):
        if kind == "check":
            if _g(self.caps, "constraint_names"):
                return _low(_g(k, "name")) == _low(_g(c, "name"))
            return self.equiv(_g(k, "expression"), _g(c, "expression"))
        if _lows(_g(k, "columns")) != _lows(_g(c, "columns")):
            return False
        if kind == "foreign_key":
            want = self.rk(self.nodes[_g(k, "ref_unique_id")]).lower()
            ref = _g(c, "ref_unique_id") or ""
            if ref.startswith("table."):
                ref = ref[len("table."):]
            return (want == ref.lower()
                    and _lows(_g(k, "referenced_columns"))
                    == _lows(_g(c, "referenced_columns")))
        return True

    def find(self, kind, k, cat_items, taken):
        for j, (ck, c) in enumerate(cat_items):
            if j in taken or ck != kind:
                continue
            if self.same(kind, k, c):
                return j
        return None

    def constraints(self, e, cat, uid, rk, prev):
        emodes = self.modes.get(uid) or {}
        desired = []
        pk = _g(e, "primary_key")
        if pk is not None:
            desired.append(("primary_key", pk))
        desired += [("unique", k) for k in _g(e, "unique_keys") or []]
        desired += [("foreign_key", k) for k in _g(e, "foreign_keys") or []]
        desired += [("check", k) for k in self._checks_of(e)]

        cat_items = []
        cpk = _g(cat, "primary_key")
        if cpk is not None:
            cat_items.append(("primary_key", cpk))
        cat_items += [("unique", k) for k in _g(cat, "unique_keys") or []]
        cat_items += [("foreign_key", k) for k in _g(cat, "foreign_keys") or []]
        cat_items += [("check", k) for k in _g(cat, "checks") or []]

        prev_checks = {}
        if prev is not None:
            for pc in self._checks_of(prev):
                prev_checks.setdefault(_low(_g(pc, "name")), pc)

        taken = set()
        kept = []
        replaced = []
        for kind, k in desired:
            name = _g(k, "name")
            mode = emodes.get(name, "native")
            if mode not in ("native", "informational"):
                continue
            j = self.find(kind, k, cat_items, taken)
            if j is None:
                self.add_constraint(uid, rk, kind, k, mode)
                continue
            taken.add(j)
            if kind == "check" and _g(self.caps, "constraint_names"):
                pc = prev_checks.get(_low(name))
                if pc is not None and not self.equiv(
                        _g(pc, "expression"), _g(k, "expression")):
                    replaced.append(j)
                    self.add_constraint(uid, rk, kind, k, mode)
                    continue
            kept.append((kind, k, mode, j))

        if not _g(self.caps, "drop_constraint"):
            for kind, k in desired:
                if emodes.get(_g(k, "name"), "native") != "test":
                    continue
                j = self.find(kind, k, cat_items, taken)
                if j is not None:
                    taken.add(j)

        for j, (kind, c) in enumerate(cat_items):
            if j not in taken or j in replaced:
                self.drop_constraint(uid, rk, kind, c)

        unval = {_low(n) for n in
                 (_g(cat, "meta") or {}).get("unvalidated_constraints") or []}
        for kind, k, mode, j in kept:
            if mode != "native" or kind not in ("check", "foreign_key"):
                continue
            cname = _g(cat_items[j][1], "name")
            if _low(cname) in unval:
                self.add("validate_constraint", uid, rk, "safe",
                         "validate %s %s on %s" % (kind, cname, rk),
                         constraint=_g(k, "name"), ckind=kind,
                         detail={"name": cname})

    def add_constraint(self, uid, rk, kind, k, mode):
        name = _g(k, "name")
        detail = {"mode": mode}
        message = "add %s %s on %s" % (kind, name, rk)
        if kind == "check":
            expr = _g(k, "expression")
            detail["expression"] = expr
            message = "add check %s on %s: %s" % (name, rk, expr)
        self.add("add_constraint", uid, rk, "additive", message,
                 constraint=name, ckind=kind, detail=detail)

    def drop_constraint(self, uid, rk, kind, c):
        name = _g(c, "name")
        detail = {"name": name}
        message = "drop %s %s on %s" % (kind, name, rk)
        if kind == "check":
            expr = _g(c, "expression")
            detail["expression"] = expr
            message = "drop check %s on %s: %s" % (name, rk, expr)
        self.add("drop_constraint", uid, rk, "safe", message,
                 constraint=name, ckind=kind, detail=detail)

    # -- indexes -----------------------------------------------------------

    def indexes(self, e, cat, uid, rk):
        cat_ix = {}
        for i in _g(cat, "indexes") or []:
            cat_ix.setdefault(_low(_g(i, "name")), i)
        des_ix = {}
        for i in _g(e, "indexes") or []:
            des_ix.setdefault(_low(_g(i, "name")), i)
        for key, d in des_ix.items():
            c = cat_ix.get(key)
            if c is not None and _lows(_g(d, "columns")) == _lows(_g(c, "columns")):
                continue
            if c is not None:
                self.drop_index(uid, rk, c)
            name = _g(d, "name")
            self.add("add_index", uid, rk, "safe",
                     "add index %s on %s" % (name, rk), constraint=name)
        for key, c in cat_ix.items():
            if key not in des_ix:
                self.drop_index(uid, rk, c)

    def drop_index(self, uid, rk, c):
        name = _g(c, "name")
        self.add("drop_index", uid, rk, "safe",
                 "drop index %s on %s" % (name, rk), constraint=name,
                 detail={"name": name})

    # -- grants ------------------------------------------------------------

    def grants(self, e, uid, rk, prev):
        if not _g(self.caps, "grants"):
            return
        want = _grant_pairs(e)
        have = _grant_pairs(prev)
        for priv, role in sorted(want - have):
            self.add("grant", uid, rk, "safe",
                     "grant %s on %s to %s" % (priv, rk, role),
                     detail={"privilege": priv, "role": role})
        for priv, role in sorted(have - want):
            self.add("revoke", uid, rk, "safe",
                     "revoke %s on %s from %s" % (priv, rk, role),
                     detail={"privilege": priv, "role": role})


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load("manifest-types", "manifest_types", repo_root)
    ts = _load("type-system", "type_system", repo_root)
    return _Differ(manifest, catalog, dialect, modes, previous, mt, ts).run()
