"""Diff engine: compares a desired manifest with a catalog and lists classified changes."""

import copy
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import List, Optional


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
    "add_constraint": "additive",
    "drop_constraint": "safe",
    "add_index": "safe",
    "drop_index": "safe",
    "grant": "safe",
    "revoke": "safe",
}

_AUDIT_TABLES = ("dmt_audit", "dmt_deploy_lock")
_DECLARED = ("native", "informational")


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


def _load(repo_root, slug, name):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        ef = getattr(existing, "__file__", None)
        if ef and os.path.realpath(ef) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# helpers


def _g(obj, name, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _with_name(node, name):
    if isinstance(node, dict):
        d = dict(node)
        d["name"] = name
        return d
    c = copy.copy(node)
    c.name = name
    return c


def _lower_list(cols):
    return [str(c).lower() for c in (cols or [])]


def _encloses(s):
    depth = 0
    last = len(s) - 1
    for i, ch in enumerate(s):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i < last:
                return False
    return True


def _norm_expr(expr):
    out = []
    in_quote = False
    for ch in expr or "":
        if ch == "'":
            in_quote = not in_quote
            out.append(ch)
        elif ch == '"' and not in_quote:
            continue
        else:
            out.append(ch)
    s = "".join(out).lower()
    s = "".join(s.split())
    if s.startswith("(") and s.endswith(")") and _encloses(s):
        s = s[1:-1]
    return s


def _cmp_default(value):
    if value is None:
        return None
    return str(value).strip().lower()


def _grant_pairs(node):
    pairs = set()
    for g in _g(node, "grants") or []:
        for role in _g(g, "to") or []:
            pairs.add((_g(g, "privilege"), role))
    return pairs


_TYPE_VERB = {"widening": "widen", "narrowing": "narrow"}


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, ts, mt):
        self.manifest = manifest
        self.catalog = catalog
        self.dialect = dialect
        self.modes = modes or {}
        self.ts = ts
        self.mt = mt
        self.caps = _g(dialect, "capabilities")
        self.manifest_nodes = _g(manifest, "nodes") or {}
        prev_nodes = (_g(previous, "nodes") or {}) if previous is not None else {}
        self.prev_entities = {
            uid: n for uid, n in prev_nodes.items()
            if _g(n, "resource_type") == "entity"
        }
        name = _g(dialect, "name")
        self.adapter_key = _g(dialect, "variant") if name == "tsql" else name
        self.changes = []
        self.early = set()
        self.warnings = []

    def rk(self, node):
        return self.mt.relation_key(node)

    def add(self, kind, uid, key, message, *, classification=None, column=None,
            constraint=None, constraint_kind=None, detail=None):
        ch = Change(
            kind=kind,
            unique_id=uid,
            relation_key=key,
            classification=classification or _CLASS[kind],
            column=column,
            constraint=constraint,
            constraint_kind=constraint_kind,
            detail=detail if detail is not None else {},
            message=message,
        )
        self.changes.append(ch)
        return ch

    # -- top level ----------------------------------------------------------

    def run(self):
        by_key = {}
        for n in (_g(self.catalog, "nodes") or {}).values():
            if str(_g(n, "name") or "").lower() in _AUDIT_TABLES:
                continue
            by_key[self.rk(n)] = n

        prev_keys = {self.rk(n) for n in self.prev_entities.values()}
        matched = set()

        for e in self.manifest_nodes.values():
            if _g(e, "resource_type") != "entity":
                continue
            key = self.rk(e)
            uid = _g(e, "unique_id")
            cat = by_key.get(key)
            old_key = None
            renamed_from = _g(e, "renamed_from")
            if cat is None and renamed_from:
                old_key = self.rk(_with_name(e, renamed_from))
                cat = by_key.get(old_key)
            if cat is None:
                self.add("create_table", uid, key, "create table %s" % key)
                self.grants(e, key, set())
                continue
            if old_key is not None:
                matched.add(old_key)
                self.add(
                    "rename_table", uid, key,
                    "rename table %s to %s" % (old_key, key),
                    detail={"from": renamed_from, "to": _g(e, "name")},
                )
            else:
                matched.add(key)
            self.compare(e, cat, key)

        unmanaged = []
        for key, n in by_key.items():
            if key in matched:
                continue
            if key in prev_keys:
                self.add("drop_table", _g(n, "unique_id"), key, "drop table %s" % key)
            else:
                unmanaged.append(key)

        def sort_key(c):
            rank = _RANK[c.kind]
            if id(c) in self.early:
                rank = _RANK["add_constraint"] - 0.5
            name = c.column or c.constraint or ""
            return (
                c.relation_key,
                rank,
                name,
                str(c.detail.get("privilege", "")),
                str(c.detail.get("role", "")),
            )

        changes = sorted(self.changes, key=sort_key)
        return ChangeSet(changes=changes, unmanaged=sorted(unmanaged),
                         warnings=self.warnings)

    # -- per matched node ---------------------------------------------------

    def physical(self, node):
        return (_g(node, "physical") or {}).get(self.adapter_key) or {}

    def compare(self, e, cat, key):
        uid = _g(e, "unique_id")
        prev = self.prev_entities.get(uid)
        if prev is not None and self.physical(prev) != self.physical(e):
            self.add(
                "rebuild_table", uid, key,
                "rebuild table %s: physical options changed" % key,
                detail={"reason": "physical options changed"},
            )
            self.grants(e, key, _grant_pairs(prev))
            return
        self.columns(e, cat, key)
        if _g(self.caps, "comments"):
            want = _g(e, "description") or ""
            have = _g(cat, "description") or ""
            if want != have:
                self.add(
                    "alter_table_comment", uid, key,
                    "change comment of table %s" % key,
                    detail={"from": have, "to": want},
                )
        self.constraints(e, cat, key, prev)
        if _g(self.caps, "indexes"):
            self.indexes(e, cat, key)
        self.grants(e, key, _grant_pairs(prev) if prev is not None else set())

    def columns(self, e, cat, key):
        uid = _g(e, "unique_id")
        cat_cols = {}
        for cc in _g(cat, "columns") or []:
            cat_cols[str(_g(cc, "name")).lower()] = cc
        used = set()
        pairs = []
        pending = []
        for dc in _g(e, "columns") or []:
            lname = str(_g(dc, "name")).lower()
            if lname in cat_cols:
                used.add(lname)
                pairs.append((dc, cat_cols[lname]))
            else:
                pending.append(dc)
        unmatched = []
        for dc in pending:
            rf = _g(dc, "renamed_from")
            lrf = str(rf).lower() if rf else None
            if lrf is not None and lrf in cat_cols and lrf not in used:
                used.add(lrf)
                cc = cat_cols[lrf]
                self.add(
                    "rename_column", uid, key,
                    "rename column %s.%s to %s" % (key, _g(cc, "name"), _g(dc, "name")),
                    column=_g(dc, "name"),
                    detail={"from": _g(cc, "name"), "to": _g(dc, "name")},
                )
                pairs.append((dc, cc))
            else:
                unmatched.append(dc)
        for dc in unmatched:
            name = _g(dc, "name")
            self.add(
                "add_column", uid, key, "add column %s.%s" % (key, name),
                column=name,
                detail={"requires_empty_table":
                        (not _g(dc, "nullable")) and _g(dc, "default") is None},
            )
        for lname, cc in cat_cols.items():
            if lname not in used:
                name = _g(cc, "name")
                self.add("drop_column", uid, key, "drop column %s.%s" % (key, name),
                         column=name)
        for dc, cc in pairs:
            self.column(e, key, dc, cc)

    def column(self, e, key, dc, cc):
        d = self.dialect
        uid = _g(e, "unique_id")
        name = _g(dc, "name")
        to_type = d.normalize_physical(d.render_type(_g(dc, "type")))
        phys = _g(_g(cc, "meta") or {}, "physical_type")
        if phys is None:
            from_type = d.normalize_physical(d.render_type(_g(cc, "type")))
        else:
            from_type = d.normalize_physical(phys)
        if to_type != from_type:
            try:
                old = self.ts.parse_type(_g(cc, "type"))
            except self.ts.TypeParseError:
                change = "incompatible"
            else:
                change = self.ts.classify_change(old, self.ts.parse_type(_g(dc, "type")))
            if change != "identical":
                verb = _TYPE_VERB.get(change, "change type of")
                self.add(
                    "alter_column_type", uid, key,
                    "%s %s.%s from %s to %s" % (verb, key, name, from_type, to_type),
                    classification="safe" if change == "widening" else "destructive",
                    column=name,
                    detail={"from_type": from_type, "to_type": to_type, "change": change},
                )
        want_null = bool(_g(dc, "nullable"))
        if want_null != bool(_g(cc, "nullable")):
            self.add(
                "alter_column_nullable", uid, key,
                "make %s.%s %s" % (key, name, "nullable" if want_null else "not null"),
                column=name, detail={"nullable": want_null},
            )
        d_ident = bool(_g(dc, "identity"))
        c_ident = bool(_g(cc, "identity"))
        if not d_ident and not c_ident:
            dd = _g(dc, "default")
            want = None if dd is None else d.normalize_default(d.render_default(str(dd)))
            have = _g(cc, "default")
            if _cmp_default(want) != _cmp_default(have):
                self.add(
                    "alter_column_default", uid, key,
                    "change default of %s.%s from %s to %s" % (key, name, have, want),
                    column=name, detail={"from": have, "to": want},
                )
        if _g(self.caps, "comments"):
            want_c = _g(dc, "description") or ""
            have_c = _g(cc, "description") or ""
            if want_c != have_c:
                self.add(
                    "alter_column_comment", uid, key,
                    "change comment of column %s.%s" % (key, name),
                    column=name, detail={"from": have_c, "to": want_c},
                )
        if d_ident != c_ident:
            self.warnings.append("cannot change identity of %s.%s" % (key, name))

    # -- constraints --------------------------------------------------------

    def _desired_ref_key(self, fk):
        node = self.manifest_nodes.get(_g(fk, "ref_unique_id"))
        return self.rk(node).lower() if node is not None else None

    @staticmethod
    def _catalog_ref_key(fk):
        rid = str(_g(fk, "ref_unique_id") or "")
        return rid.split(".", 1)[-1].lower()

    def constraints(self, e, cat, key, prev):
        uid = _g(e, "unique_id")
        emodes = self.modes.get(uid, {})
        by_name = bool(_g(self.caps, "constraint_names"))

        def keys_match(dk, ck):
            return _lower_list(_g(dk, "columns")) == _lower_list(_g(ck, "columns"))

        def fk_match(dk, ck):
            return (
                _lower_list(_g(dk, "columns")) == _lower_list(_g(ck, "columns"))
                and self._desired_ref_key(dk) == self._catalog_ref_key(ck)
                and _lower_list(_g(dk, "referenced_columns"))
                == _lower_list(_g(ck, "referenced_columns"))
            )

        def check_match(dk, ck):
            if by_name:
                return str(_g(dk, "name")).lower() == str(_g(ck, "name")).lower()
            return _norm_expr(_g(dk, "expression")) == _norm_expr(_g(ck, "expression"))

        d_pk = _g(e, "primary_key")
        c_pk = _g(cat, "primary_key")
        desired_checks = list(_g(e, "checks") or []) + list(
            self.dialect.accepted_value_checks(e))
        prev_checks = {}
        if prev is not None:
            for ck in list(_g(prev, "checks") or []) + list(
                    self.dialect.accepted_value_checks(prev)):
                prev_checks[str(_g(ck, "name")).lower()] = _norm_expr(_g(ck, "expression"))

        groups = [
            ("primary_key", [d_pk] if d_pk is not None else [],
             [c_pk] if c_pk is not None else [], keys_match),
            ("unique", list(_g(e, "unique_keys") or []),
             list(_g(cat, "unique_keys") or []), keys_match),
            ("foreign_key", list(_g(e, "foreign_keys") or []),
             list(_g(cat, "foreign_keys") or []), fk_match),
            ("check", desired_checks, list(_g(cat, "checks") or []), check_match),
        ]
        keep_test = not _g(self.caps, "drop_constraint")

        for kind, desired, catalog_list, match in groups:
            used = set()

            def find(dk):
                for i, ck in enumerate(catalog_list):
                    if i not in used and match(dk, ck):
                        return i
                return None

            for dk in desired:
                name = _g(dk, "name")
                mode = emodes.get(name)
                if mode in _DECLARED:
                    idx = find(dk)
                    if idx is None:
                        self._add_constraint(uid, key, kind, name, mode)
                        continue
                    used.add(idx)
                    if kind == "check" and by_name:
                        lname = str(name).lower()
                        if lname in prev_checks and prev_checks[lname] != _norm_expr(
                                _g(dk, "expression")):
                            ch = self._drop_constraint(
                                uid, key, kind, _g(catalog_list[idx], "name"))
                            self.early.add(id(ch))
                            self._add_constraint(uid, key, kind, name, mode)
                elif mode == "test" and keep_test:
                    idx = find(dk)
                    if idx is not None:
                        used.add(idx)
            for i, ck in enumerate(catalog_list):
                if i not in used:
                    self._drop_constraint(uid, key, kind, _g(ck, "name"))

    def _add_constraint(self, uid, key, kind, name, mode):
        return self.add(
            "add_constraint", uid, key, "add %s %s on %s" % (kind, name, key),
            constraint=name, constraint_kind=kind, detail={"mode": mode},
        )

    def _drop_constraint(self, uid, key, kind, name):
        return self.add(
            "drop_constraint", uid, key, "drop %s %s on %s" % (kind, name, key),
            constraint=name, constraint_kind=kind, detail={"name": name},
        )

    # -- indexes and grants -------------------------------------------------

    def indexes(self, e, cat, key):
        uid = _g(e, "unique_id")
        cat_ix = {str(_g(i, "name")).lower(): i for i in _g(cat, "indexes") or []}
        des_ix = {str(_g(i, "name")).lower(): i for i in _g(e, "indexes") or []}
        for lname, di in des_ix.items():
            ci = cat_ix.get(lname)
            name = _g(di, "name")
            if ci is not None:
                if _lower_list(_g(di, "columns")) == _lower_list(_g(ci, "columns")):
                    continue
                cname = _g(ci, "name")
                self.add("drop_index", uid, key, "drop index %s on %s" % (cname, key),
                         constraint=cname, detail={"name": cname})
            self.add("add_index", uid, key, "add index %s on %s" % (name, key),
                     constraint=name)
        for lname, ci in cat_ix.items():
            if lname not in des_ix:
                cname = _g(ci, "name")
                self.add("drop_index", uid, key, "drop index %s on %s" % (cname, key),
                         constraint=cname, detail={"name": cname})

    def grants(self, e, key, prev_pairs):
        if not _g(self.caps, "grants"):
            return
        uid = _g(e, "unique_id")
        want = _grant_pairs(e)
        for priv, role in sorted(want - prev_pairs, key=str):
            self.add("grant", uid, key, "grant %s on %s to %s" % (priv, key, role),
                     detail={"privilege": priv, "role": role})
        for priv, role in sorted(prev_pairs - want, key=str):
            self.add("revoke", uid, key, "revoke %s on %s from %s" % (priv, key, role),
                     detail={"privilege": priv, "role": role})


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    ts = _load(repo_root, "type-system", "type_system")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    return _Differ(manifest, catalog, dialect, modes, previous, ts, mt).run()
