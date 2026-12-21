"""Diff engine: compares a desired manifest with a target's catalog and
lists every difference as a classified change."""
from __future__ import annotations

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect as _SqlglotDialect


_KIND_ORDER = [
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
_ORDER = {k: i for i, k in enumerate(_KIND_ORDER)}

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

_AUDIT = {"dmt_audit", "dmt_deploy_lock"}
_DECLARED = ("native", "informational")


@dataclass
class Change:
    kind: str
    unique_id: Optional[str] = None
    relation_key: Optional[str] = None
    classification: Optional[str] = None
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


# --------------------------------------------------------------------------
# helpers


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent
    return os.path.dirname(here)


def _load(slug, modname, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, modname + ".py")
    existing = sys.modules.get(modname)
    if existing is not None:
        efile = getattr(existing, "__file__", None)
        if efile and os.path.realpath(efile) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname,
        path,
        submodule_search_locations=[os.path.dirname(pkg_init)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _read_dialect(name):
    try:
        _SqlglotDialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _lcols(cols):
    return [str(c).lower() for c in (cols or [])]


def _canon(tree):
    while isinstance(tree, exp.Paren):
        tree = tree.this
    for p in list(tree.find_all(exp.Paren)):
        p.replace(p.this)
    for ident in tree.find_all(exp.Identifier):
        ident.set("this", ident.name.lower())
        ident.set("quoted", False)
    return tree


def _text_norm(text):
    out = []
    in_str = False
    for ch in text:
        if ch == "'":
            in_str = not in_str
        elif ch == '"' and not in_str:
            continue
        out.append(ch)
    t = re.sub(r"\s+", "", "".join(out).lower())
    if t.startswith("(") and t.endswith(")"):
        t = t[1:-1]
    return t


def _sort_key(c):
    return (c.relation_key or "", _ORDER[c.kind], c.column or c.constraint or "", c.message)


# --------------------------------------------------------------------------


class _Differ:
    def __init__(self, manifest, dialect, modes, previous, mt, ts):
        self.nodes = _get(manifest, "nodes") or {}
        self.dialect = dialect
        self.caps = _get(dialect, "capabilities")
        self.modes = modes or {}
        self.mt = mt
        self.ts = ts
        self.changes: List[Change] = []
        self.warnings: List[str] = []
        self.maxlen = _get(self.caps, "max_identifier_length")
        name = _get(dialect, "name")
        self.read = _read_dialect(name)
        self.phys_key = _get(dialect, "variant") if name == "tsql" else name
        self._eq_cache = {}
        self.prev_by_rk = {}
        for n in (_get(previous, "nodes") or {}).values():
            if _get(n, "resource_type") == "entity":
                self.prev_by_rk[self.rk(n)] = n

    # ---------------------------------------------------------------- basics

    def rk(self, node):
        return getattr(self.mt, "relation_key")(node)

    def cap(self, name):
        return _get(self.caps, name)

    def nkey(self, name):
        return (name or "").lower()[: self.maxlen]

    def add(self, uid, rk, kind, *, classification=None, column=None,
            constraint=None, constraint_kind=None, detail=None, message=""):
        ch = Change(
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
        self.changes.append(ch)
        return ch

    def equiv(self, a, b):
        key = (a, b)
        if key not in self._eq_cache:
            try:
                ta = _canon(sqlglot.parse_one(a, read=self.read))
                tb = _canon(sqlglot.parse_one(b, read=self.read))
                res = ta == tb
            except Exception:
                res = _text_norm(a) == _text_norm(b)
            self._eq_cache[key] = res
        return self._eq_cache[key]

    def in_list(self, text):
        try:
            tree = _canon(sqlglot.parse_one(text, read=self.read))
        except Exception:
            return None
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column):
            return None
        if not tree.expressions:
            return None
        values = set()
        for v in tree.expressions:
            if isinstance(v, exp.Boolean):
                values.add(("b", bool(v.this)))
            elif isinstance(v, exp.Literal) and v.is_string:
                values.add(("s", v.this))
            elif isinstance(v, exp.Literal):
                values.add(("n", Decimal(v.this)))
            elif (isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal)
                  and not v.this.is_string):
                values.add(("n", -Decimal(v.this.this)))
            else:
                return None
        return tree.this.name.lower(), values

    def checks_of(self, node):
        return list(_get(node, "checks") or []) + list(
            self.dialect.accepted_value_checks(node))

    # ---------------------------------------------------------------- run

    def run(self, catalog):
        cat = {}
        for n in (_get(catalog, "nodes") or {}).values():
            if str(_get(n, "name") or "").lower() in _AUDIT:
                continue
            cat[self.rk(n)] = n

        matched = set()
        entities = sorted(
            (n for n in self.nodes.values() if _get(n, "resource_type") == "entity"),
            key=lambda n: _get(n, "unique_id") or "",
        )
        for e in entities:
            uid = _get(e, "unique_id")
            rk = self.rk(e)
            crk = rk
            node = cat.get(rk)
            renamed = False
            old = _get(e, "renamed_from")
            if node is None and old:
                alias = copy.copy(e)
                alias.name = old
                crk = self.rk(alias)
                node = cat.get(crk)
                renamed = node is not None
            if node is None:
                self.add(uid, rk, "create_table", message=f"create table {rk}")
                self.grants(e, uid, rk, None)
                continue
            matched.add(crk)
            self.entity(e, uid, rk, node, crk, renamed)

        unmanaged = []
        for crk in sorted(cat):
            if crk in matched:
                continue
            if crk in self.prev_by_rk:
                self.add(_get(cat[crk], "unique_id"), crk, "drop_table",
                         message=f"drop table {crk}")
            else:
                unmanaged.append(crk)

        return ChangeSet(
            changes=sorted(self.changes, key=_sort_key),
            unmanaged=unmanaged,
            warnings=self.warnings,
        )

    # ---------------------------------------------------------------- entity

    def entity(self, e, uid, rk, node, crk, renamed):
        prev = self.prev_by_rk.get(crk)
        if renamed:
            self.add(uid, rk, "rename_table",
                     detail={"from": _get(node, "name"), "to": _get(e, "name")},
                     message=f"rename table {crk} to {rk}")
        if prev is not None:
            before = (_get(prev, "physical") or {}).get(self.phys_key) or {}
            after = (_get(e, "physical") or {}).get(self.phys_key) or {}
            if before != after:
                self.add(uid, rk, "rebuild_table",
                         detail={"reason": "physical options changed"},
                         message=f"rebuild table {rk}: physical options changed")
                self.grants(e, uid, rk, prev)
                return
        self.columns(e, uid, rk, node)
        if self.cap("comments"):
            want = _get(e, "description") or ""
            have = _get(node, "description") or ""
            if want != have:
                self.add(uid, rk, "alter_table_comment",
                         detail={"from": have, "to": want},
                         message=f"change comment of {rk}")
        self.constraints(e, uid, rk, node, prev)
        if self.cap("indexes"):
            self.indexes(e, uid, rk, node)
        self.grants(e, uid, rk, prev)

    # ---------------------------------------------------------------- columns

    def columns(self, e, uid, rk, node):
        cat_cols = {}
        for cc in _get(node, "columns") or []:
            cat_cols.setdefault(str(_get(cc, "name")).lower(), cc)
        used = set()
        pairs = []
        pending = []
        for c in _get(e, "columns") or []:
            k = str(_get(c, "name")).lower()
            if k in cat_cols:
                used.add(k)
                pairs.append((c, cat_cols[k]))
            else:
                pending.append(c)
        for c in pending:
            name = _get(c, "name")
            old = _get(c, "renamed_from")
            k = old.lower() if old else None
            if k in cat_cols and k not in used:
                used.add(k)
                cc = cat_cols[k]
                self.add(uid, rk, "rename_column", column=name,
                         detail={"from": _get(cc, "name"), "to": name},
                         message=f"rename column {rk}.{_get(cc, 'name')} to {name}")
                pairs.append((c, cc))
                continue
            requires_empty = (not _get(c, "nullable")) and _get(c, "default") is None
            self.add(uid, rk, "add_column", column=name,
                     detail={"requires_empty_table": requires_empty},
                     message=f"add column {rk}.{name}")
            desc = _get(c, "description") or ""
            if self.cap("comments") and desc:
                self.add(uid, rk, "alter_column_comment", column=name,
                         detail={"from": "", "to": desc},
                         message=f"change comment of {rk}.{name}")
        for c, cc in pairs:
            self.column(uid, rk, c, cc)
        for cc in _get(node, "columns") or []:
            if str(_get(cc, "name")).lower() not in used:
                name = _get(cc, "name")
                self.add(uid, rk, "drop_column", column=name,
                         message=f"drop column {rk}.{name}")

    def column(self, uid, rk, c, cc):
        d = self.dialect
        name = _get(c, "name")
        want = d.normalize_physical(d.render_type(_get(c, "type")))
        pt = (_get(cc, "meta") or {}).get("physical_type")
        if pt:
            have = d.normalize_physical(pt)
        else:
            have = d.normalize_physical(d.render_type(_get(cc, "type")))
        if want != have:
            ts = self.ts
            try:
                change = ts.classify_change(ts.parse_type(_get(cc, "type")),
                                            ts.parse_type(_get(c, "type")))
            except ts.TypeParseError:
                change = "incompatible"
            if change != "identical":
                verb = {"widening": "widen", "narrowing": "narrow"}.get(change, "change type of")
                self.add(uid, rk, "alter_column_type",
                         classification="safe" if change == "widening" else "destructive",
                         column=name,
                         detail={"from_type": have, "to_type": want, "change": change},
                         message=f"{verb} {rk}.{name} from {have} to {want}")

        nullable = bool(_get(c, "nullable"))
        if nullable != bool(_get(cc, "nullable")):
            self.add(uid, rk, "alter_column_nullable", column=name,
                     detail={"nullable": nullable},
                     message=f"make {rk}.{name} {'nullable' if nullable else 'not null'}")

        ident = bool(_get(c, "identity"))
        cat_ident = bool(_get(cc, "identity"))
        if ident != cat_ident:
            self.warnings.append(f"cannot change identity of {rk}.{name}")
        elif not ident:
            raw = _get(c, "default")
            want_d = None if raw is None else d.normalize_default(d.render_default(raw))
            have_d = _get(cc, "default")
            if self.dnorm(want_d) != self.dnorm(have_d):
                self.add(uid, rk, "alter_column_default", column=name,
                         detail={"from": have_d, "to": want_d},
                         message=f"change default of {rk}.{name} from {have_d} to {want_d}")

        if self.cap("comments"):
            want_c = _get(c, "description") or ""
            have_c = _get(cc, "description") or ""
            if want_c != have_c:
                self.add(uid, rk, "alter_column_comment", column=name,
                         detail={"from": have_c, "to": want_c},
                         message=f"change comment of {rk}.{name}")

    @staticmethod
    def dnorm(value):
        return None if value is None else str(value).strip().lower()

    # ---------------------------------------------------------------- constraints

    def matches(self, kind, k, ck):
        if kind in ("primary_key", "unique"):
            return _lcols(_get(k, "columns")) == _lcols(_get(ck, "columns"))
        if kind == "foreign_key":
            want_ref = self.rk(self.nodes[_get(k, "ref_unique_id")]).lower()
            have_ref = str(_get(ck, "ref_unique_id")).removeprefix("table.").lower()
            return (_lcols(_get(k, "columns")) == _lcols(_get(ck, "columns"))
                    and want_ref == have_ref
                    and _lcols(_get(k, "referenced_columns"))
                    == _lcols(_get(ck, "referenced_columns")))
        if self.cap("constraint_names"):
            return self.nkey(_get(k, "name")) == self.nkey(_get(ck, "name"))
        return self.equiv(_get(k, "expression"), _get(ck, "expression"))

    def redefined(self, prev, k):
        key = self.nkey(_get(k, "name"))
        for pk in self.checks_of(prev) if prev is not None else []:
            if self.nkey(_get(pk, "name")) == key:
                return not self.equiv(_get(pk, "expression"), _get(k, "expression"))
        return False

    def constraints(self, e, uid, rk, node, prev):
        m = self.modes.get(uid) or {}
        desired = []
        pk = _get(e, "primary_key")
        if pk is not None:
            desired.append(("primary_key", pk))
        desired += [("unique", k) for k in _get(e, "unique_keys") or []]
        desired += [("foreign_key", k) for k in _get(e, "foreign_keys") or []]
        desired += [("check", k) for k in self.checks_of(e)]

        cat = []
        cpk = _get(node, "primary_key")
        if cpk is not None:
            cat.append({"kind": "primary_key", "obj": cpk, "claimed": False})
        cat += [{"kind": "unique", "obj": k, "claimed": False}
                for k in _get(node, "unique_keys") or []]
        cat += [{"kind": "foreign_key", "obj": k, "claimed": False}
                for k in _get(node, "foreign_keys") or []]
        cat += [{"kind": "check", "obj": k, "claimed": False}
                for k in _get(node, "checks") or []]

        unvalidated = {str(n).lower() for n in
                       (_get(node, "meta") or {}).get("unvalidated_constraints") or []}

        ordered = [(kind, k, m.get(_get(k, "name"))) for kind, k in desired
                   if m.get(_get(k, "name")) in _DECLARED]
        if not self.cap("drop_constraint"):
            ordered += [(kind, k, "test") for kind, k in desired
                        if m.get(_get(k, "name")) == "test"]

        adds = []
        drops = []
        for kind, k, mode in ordered:
            hit = next((c for c in cat if not c["claimed"] and c["kind"] == kind
                        and self.matches(kind, k, c["obj"])), None)
            if hit is None:
                if mode != "test":
                    adds.append((kind, k, mode))
                continue
            hit["claimed"] = True
            if mode == "test":
                continue
            if kind == "check" and self.cap("constraint_names") and self.redefined(prev, k):
                drops.append(hit)
                adds.append((kind, k, mode))
                continue
            cname = _get(hit["obj"], "name")
            if (mode == "native" and kind in ("check", "foreign_key")
                    and str(cname).lower() in unvalidated):
                self.add(uid, rk, "validate_constraint",
                         constraint=_get(k, "name"), constraint_kind=kind,
                         detail={"name": cname},
                         message=f"validate {kind} {cname} on {rk}")
        drops += [c for c in cat if not c["claimed"]]

        dropped_checks = []
        for c in drops:
            kind = c["kind"]
            ck = c["obj"]
            cname = _get(ck, "name")
            if kind == "check":
                expr = _get(ck, "expression")
                ch = self.add(uid, rk, "drop_constraint", constraint=cname,
                              constraint_kind=kind,
                              detail={"name": cname, "expression": expr},
                              message=f"drop check {cname} on {rk}: {expr}")
                dropped_checks.append((ch, ck))
            else:
                self.add(uid, rk, "drop_constraint", constraint=cname,
                         constraint_kind=kind, detail={"name": cname},
                         message=f"drop {kind} {cname} on {rk}")
        dropped_checks.sort(key=lambda pair: _sort_key(pair[0]))

        for kind, k, mode in adds:
            name = _get(k, "name")
            if kind == "check":
                expr = _get(k, "expression")
                detail = {"mode": mode, "expression": expr}
                if mode == "native":
                    widens = self.widens(expr, dropped_checks, unvalidated)
                    if widens is not None:
                        detail["widens"] = widens
                self.add(uid, rk, "add_constraint", constraint=name,
                         constraint_kind=kind, detail=detail,
                         message=f"add check {name} on {rk}: {expr}")
            else:
                self.add(uid, rk, "add_constraint", constraint=name,
                         constraint_kind=kind, detail={"mode": mode},
                         message=f"add {kind} {name} on {rk}")

    def widens(self, expr, dropped_checks, unvalidated):
        new = self.in_list(expr)
        if new is None:
            return None
        for _, ck in dropped_checks:
            cname = _get(ck, "name")
            if str(cname).lower() in unvalidated:
                continue
            old = self.in_list(_get(ck, "expression"))
            if old is not None and old[0] == new[0] and old[1] <= new[1]:
                return cname
        return None

    # ---------------------------------------------------------------- indexes

    def indexes(self, e, uid, rk, node):
        cat_ix = {}
        for ci in _get(node, "indexes") or []:
            cat_ix.setdefault(self.nkey(_get(ci, "name")), ci)
        seen = set()
        for i in _get(e, "indexes") or []:
            name = _get(i, "name")
            k = self.nkey(name)
            ci = cat_ix.get(k)
            if ci is not None:
                seen.add(k)
                if _lcols(_get(i, "columns")) == _lcols(_get(ci, "columns")):
                    continue
                self.drop_index(uid, rk, ci)
            self.add(uid, rk, "add_index", constraint=name,
                     message=f"add index {name} on {rk}")
        for k, ci in cat_ix.items():
            if k not in seen:
                self.drop_index(uid, rk, ci)

    def drop_index(self, uid, rk, ci):
        cname = _get(ci, "name")
        self.add(uid, rk, "drop_index", constraint=cname, detail={"name": cname},
                 message=f"drop index {cname} on {rk}")

    # ---------------------------------------------------------------- grants

    @staticmethod
    def grant_pairs(node):
        return {(_get(g, "privilege"), role)
                for g in _get(node, "grants") or []
                for role in _get(g, "to") or []}

    def grants(self, e, uid, rk, prev):
        if not self.cap("grants"):
            return
        want = self.grant_pairs(e)
        had = self.grant_pairs(prev)
        for priv, role in sorted(want - had):
            self.add(uid, rk, "grant", detail={"privilege": priv, "role": role},
                     message=f"grant {priv} on {rk} to {role}")
        for priv, role in sorted(had - want):
            self.add(uid, rk, "revoke", detail={"privilege": priv, "role": role},
                     message=f"revoke {priv} on {rk} from {role}")


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None) -> ChangeSet:
    mt = _load("manifest-types", "manifest_types", repo_root)
    ts = _load("type-system", "type_system", repo_root)
    return _Differ(manifest, dialect, modes, previous, mt, ts).run(catalog)
