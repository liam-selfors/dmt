"""Diff engine: compares a desired manifest with a catalog and lists classified changes."""
import dataclasses
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal

import sqlglot
from sqlglot import exp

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
_ORDER = {k: i for i, k in enumerate(KIND_ORDER)}

CLASSIFICATION = {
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

_TYPE_VERBS = {"widening": "widen", "narrowing": "narrow", "incompatible": "change type of"}

_NUM = re.compile(r"[+-]?\d+(\.\d+)?([eE][+-]?\d+)?\Z")


@dataclass
class Change:
    kind: str
    unique_id: str
    relation_key: str
    classification: str
    column: str = None
    constraint: str = None
    constraint_kind: str = None
    detail: dict = field(default_factory=dict)
    message: str = ""


@dataclass
class ChangeSet:
    changes: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# --------------------------------------------------------------------------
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


def _load(slug, modname, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
    real = os.path.realpath(path)
    mod = sys.modules.get(modname)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == real:
        return mod
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _lower(names):
    return [str(n).lower() for n in (names or [])]


def _never(d, c):
    return False


def _pair_by_name(items, cnames, used, exact, fold):
    """Match (index, name) items to catalog names: exact spelling first, then folded."""
    out = {}
    for key in (exact, fold):
        table = {}
        for j, n in enumerate(cnames):
            if j not in used:
                table.setdefault(key(n), []).append(j)
        for i, name in items:
            if i in out:
                continue
            for j in table.get(key(name), ()):
                if j not in used:
                    out[i] = j
                    used.add(j)
                    break
    return out


def _pair_pred(items, catalog, used, same, exact):
    out = {}
    for test in (exact, same):
        for i, d in items:
            if i in out:
                continue
            for j, c in enumerate(catalog):
                if j not in used and test(d, c):
                    out[i] = j
                    used.add(j)
                    break
    return out


def _sqlglot_dialect(name):
    from sqlglot.dialects.dialect import Dialect

    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _strip_parens(tree):
    tree = tree.copy()
    while isinstance(tree, exp.Paren):
        tree = tree.this
    for p in list(tree.find_all(exp.Paren)):
        p.replace(p.this)
    return tree


def _lower_idents(tree):
    for ident in list(tree.find_all(exp.Identifier)):
        ident.replace(exp.Identifier(this=ident.name.lower(), quoted=False))
    return tree


def _encloses(s):
    depth = 0
    for i, ch in enumerate(s):
        depth += (ch == "(") - (ch == ")")
        if depth == 0:
            return i == len(s) - 1
    return False


def _textnorm(text):
    out = []
    in_str = False
    for ch in text:
        if ch == "'":
            in_str = not in_str
        if ch != '"' or in_str:
            out.append(ch)
    s = re.sub(r"\s+", "", "".join(out).lower())
    if s.startswith("(") and _encloses(s):
        s = s[1:-1]
    return s


def _defaults_equal(want, have):
    if want is None or have is None:
        return want is None and have is None
    w = want.strip()
    h = have.strip()
    if _NUM.match(w):
        hn = h[1:-1] if len(h) >= 2 and h[0] == "'" and h[-1] == "'" else h
        if _NUM.match(hn):
            return Decimal(w) == Decimal(hn)
    return w.lower() == h.lower()


def _literal(v):
    if isinstance(v, exp.Boolean):
        return ("b", bool(v.this))
    if isinstance(v, exp.Literal):
        return ("s", v.this) if v.is_string else ("n", Decimal(v.this))
    if isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal) and v.this.is_number:
        return ("n", -Decimal(v.this.this))
    return None


# --------------------------------------------------------------------------


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, ts, mt):
        self.manifest = manifest
        self.catalog = catalog
        self.dialect = dialect
        self.modes = modes
        self.previous = previous
        self.ts = ts
        self.mt = mt
        self.caps = _g(dialect, "capabilities")
        self.name = _g(dialect, "name")
        self.sg = _sqlglot_dialect(self.name)
        self.limit = _g(self.caps, "max_identifier_length")
        self.phys_key = _g(dialect, "variant") if self.name == "tsql" else self.name
        self.changes = []
        self.warnings = []
        self.cache = {}

    # names -----------------------------------------------------------------
    def rk(self, node):
        return self.mt.relation_key(node)

    def cut(self, name):
        return str(name)[: self.limit]

    def cutfold(self, name):
        return str(name)[: self.limit].lower()

    # expressions -----------------------------------------------------------
    def canon(self, text):
        if text not in self.cache:
            try:
                tree = sqlglot.parse_one(text, read=self.sg)
            except Exception:
                tree = None
            else:
                tree = _lower_idents(_strip_parens(tree))
            self.cache[text] = tree
        return self.cache[text]

    def equiv(self, a, b):
        ta = self.canon(a)
        tb = self.canon(b)
        if ta is None or tb is None:
            return _textnorm(a) == _textnorm(b)
        return ta == tb

    def in_list(self, text):
        tree = self.canon(text)
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column) or not tree.expressions:
            return None
        vals = []
        for v in tree.expressions:
            lit = _literal(v)
            if lit is None:
                return None
            vals.append(lit)
        return tree.this.name.lower(), vals

    # output ----------------------------------------------------------------
    def add(self, uid, rk, kind, detail, message, *, column=None, constraint=None,
            constraint_kind=None, classification=None):
        ch = Change(kind, uid, rk, classification or CLASSIFICATION[kind], column,
                    constraint, constraint_kind, detail, message)
        self.changes.append(ch)
        return ch

    def phys(self, type_text):
        return self.dialect.normalize_physical(self.dialect.render_type(type_text))

    def physical(self, node):
        return (node.physical or {}).get(self.phys_key) or {}

    # main ------------------------------------------------------------------
    def run(self):
        cat = {}
        for n in self.catalog.nodes.values():
            if _g(n, "name").lower() in AUDIT_TABLES:
                continue
            cat[self.rk(n)] = n
        matched = set()
        for e in self.manifest.nodes.values():
            if e.resource_type != "entity":
                continue
            rk = self.rk(e)
            node = cat.get(rk)
            renamed = None
            if node is None and e.renamed_from:
                old = self.rk(dataclasses.replace(e, name=e.renamed_from))
                node = cat.get(old)
                if node is not None:
                    renamed = old
            prev = self.previous.nodes.get(e.unique_id) if self.previous is not None else None
            if node is None:
                self.add(e.unique_id, rk, "create_table", {}, f"create table {rk}")
            else:
                matched.add(renamed or rk)
                self.entity(e, rk, node, prev, renamed)
            self.grants(e, rk, prev)

        prev_rks = set()
        if self.previous is not None:
            for n in self.previous.nodes.values():
                if n.resource_type == "entity":
                    prev_rks.add(self.rk(n))
        unmanaged = []
        for crk, n in cat.items():
            if crk in matched:
                continue
            if crk in prev_rks:
                self.add(_g(n, "unique_id"), crk, "drop_table", {}, f"drop table {crk}")
            else:
                unmanaged.append(crk)

        self.changes.sort(key=lambda c: (c.relation_key, _ORDER[c.kind], c.column or c.constraint or ""))
        return ChangeSet(changes=self.changes, unmanaged=sorted(unmanaged), warnings=self.warnings)

    def entity(self, e, rk, node, prev, renamed):
        uid = e.unique_id
        if renamed:
            self.add(uid, rk, "rename_table", {"from": e.renamed_from, "to": e.name},
                     f"rename table {renamed} to {rk}")
        if prev is not None and self.physical(prev) != self.physical(e):
            self.add(uid, rk, "rebuild_table", {"reason": "physical options changed"},
                     f"rebuild {rk}: physical options changed")
            return
        self.columns(e, rk, node)
        if self.caps.comments and (e.description or "") != (node.description or ""):
            self.add(uid, rk, "alter_table_comment",
                     {"from": node.description or "", "to": e.description or ""},
                     f"change comment of {rk}")
        self.constraints(e, rk, node, prev)
        if self.caps.indexes:
            self.indexes(e, rk, node)

    # columns ---------------------------------------------------------------
    def columns(self, e, rk, node):
        uid = e.unique_id
        dcols = e.columns
        ccols = node.columns
        cnames = [c.name for c in ccols]
        used = set()
        pairs = _pair_by_name([(i, d.name) for i, d in enumerate(dcols)], cnames, used,
                              lambda s: s, str.lower)
        rest = [(i, d.renamed_from) for i, d in enumerate(dcols) if i not in pairs and d.renamed_from]
        ren = _pair_by_name(rest, cnames, used, lambda s: s, str.lower)
        for i, d in enumerate(dcols):
            if i in pairs:
                self.compare_column(uid, rk, d, ccols[pairs[i]])
            elif i in ren:
                c = ccols[ren[i]]
                self.add(uid, rk, "rename_column", {"from": c.name, "to": d.name},
                         f"rename column {rk}.{c.name} to {d.name}", column=d.name)
                self.compare_column(uid, rk, d, c)
            else:
                req = (not d.nullable) and d.default is None
                self.add(uid, rk, "add_column", {"requires_empty_table": req},
                         f"add column {rk}.{d.name}", column=d.name)
                if self.caps.comments and d.description:
                    self.add(uid, rk, "alter_column_comment", {"from": "", "to": d.description},
                             f"change comment of {rk}.{d.name}", column=d.name)
        for j, c in enumerate(ccols):
            if j not in used:
                self.add(uid, rk, "drop_column", {}, f"drop column {rk}.{c.name}", column=c.name)

    def compare_column(self, uid, rk, d, c):
        col = d.name
        want = self.phys(d.type)
        meta = c.meta or {}
        if meta.get("physical_type") is not None:
            have = self.dialect.normalize_physical(meta["physical_type"])
        else:
            have = self.phys(c.type)
        if want != have:
            try:
                change = self.ts.classify_change(self.ts.parse_type(c.type), self.ts.parse_type(d.type))
            except self.ts.TypeParseError:
                change = "incompatible"
            if change != "identical":
                self.add(uid, rk, "alter_column_type",
                         {"from_type": have, "to_type": want, "change": change},
                         f"{_TYPE_VERBS[change]} {rk}.{col} from {have} to {want}",
                         column=col,
                         classification="safe" if change == "widening" else "destructive")
        if d.nullable != c.nullable:
            self.add(uid, rk, "alter_column_nullable", {"nullable": d.nullable},
                     f"set {rk}.{col} {'nullable' if d.nullable else 'not null'}", column=col)
        if d.identity != c.identity:
            self.warnings.append(f"cannot change identity of {rk}.{col}")
        elif not d.identity:
            self.compare_default(uid, rk, d, c)
        if self.caps.comments and (d.description or "") != (c.description or ""):
            self.add(uid, rk, "alter_column_comment",
                     {"from": c.description or "", "to": d.description or ""},
                     f"change comment of {rk}.{col}", column=col)

    def compare_default(self, uid, rk, d, c):
        col = d.name
        if _g(d, "default_sql", False):
            want = d.default
            printed = _g(c, "default_printed")
            have = printed if printed is not None else c.default
            same = (want is None and have is None) or (
                want is not None and have is not None and self.equiv(want, have))
            if not same:
                self.add(uid, rk, "alter_column_default", {"from": have, "to": want, "sql": True},
                         f"change default of {rk}.{col} from {have} to {want}", column=col)
            return
        want = None if d.default is None else self.dialect.normalize_default(
            self.dialect.render_default(d.default))
        have = c.default
        if not _defaults_equal(want, have):
            self.add(uid, rk, "alter_column_default", {"from": have, "to": want},
                     f"change default of {rk}.{col} from {have} to {want}", column=col)

    # constraints -----------------------------------------------------------
    def ref_rk(self, ref):
        n = self.manifest.nodes.get(ref)
        return self.rk(n).lower() if n is not None else None

    def preds(self, kind):
        if kind == "check":
            return (lambda d, c: self.equiv(_g(d, "expression"), _g(c, "expression"))), _never
        if kind == "foreign_key":
            def same(d, c):
                return (_lower(_g(d, "columns")) == _lower(_g(c, "columns"))
                        and _lower(_g(d, "referenced_columns")) == _lower(_g(c, "referenced_columns"))
                        and self.ref_rk(_g(d, "ref_unique_id"))
                        == re.sub(r"^table\.", "", _g(c, "ref_unique_id")).lower())
        else:
            def same(d, c):
                return _lower(_g(d, "columns")) == _lower(_g(c, "columns"))
        return same, (lambda d, c: same(d, c) and _g(d, "name") == _g(c, "name"))

    def match_kind(self, kind, desired, cat, emodes):
        used = set()
        match = {}
        for phase in (("native", "informational"), ("test",)):
            items = [(i, d) for i, d in enumerate(desired) if emodes.get(_g(d, "name")) in phase]
            if kind == "check" and self.caps.constraint_names:
                match.update(_pair_by_name([(i, _g(d, "name")) for i, d in items],
                                           [_g(c, "name") for c in cat], used,
                                           self.cut, self.cutfold))
            else:
                same, exact = self.preds(kind)
                match.update(_pair_pred(items, cat, used, same, exact))
        return match

    def check_changed(self, d, pchecks):
        key = self.cutfold(_g(d, "name"))
        for p in pchecks:
            if self.cutfold(_g(p, "name")) == key:
                return not self.equiv(_g(p, "expression"), _g(d, "expression"))
        return False

    def constraints(self, e, rk, node, prev):
        uid = e.unique_id
        emodes = self.modes.get(uid) or {}
        unval = {str(n).lower() for n in (node.meta or {}).get("unvalidated_constraints", ())}
        pchecks = (list(prev.checks) + list(self.dialect.accepted_value_checks(prev))
                   if prev is not None else [])
        kinds = [
            ("primary_key",
             [e.primary_key] if e.primary_key is not None else [],
             [node.primary_key] if node.primary_key is not None else []),
            ("unique", e.unique_keys, node.unique_keys),
            ("foreign_key", e.foreign_keys, node.foreign_keys),
            ("check", list(e.checks) + list(self.dialect.accepted_value_checks(e)), node.checks),
        ]
        dropped = []
        adds = []
        for kind, desired, cat in kinds:
            match = self.match_kind(kind, desired, cat, emodes)
            keep = set()
            warn = set()
            for i, d in enumerate(desired):
                name = _g(d, "name")
                mode = emodes.get(name)
                if mode not in ("native", "informational", "test"):
                    continue
                j = match.get(i)
                if mode == "test":
                    if j is not None and not self.caps.drop_constraint and kind != "foreign_key":
                        keep.add(j)
                        warn.add(j)
                    continue
                if (j is not None and kind == "check" and self.caps.constraint_names
                        and self.check_changed(d, pchecks)):
                    j = None
                if j is None:
                    detail = {"mode": mode}
                    if kind == "check":
                        expr = _g(d, "expression")
                        detail["expression"] = expr
                        msg = f"add check {name} on {rk}: {expr}"
                    else:
                        msg = f"add {kind} {name} on {rk}"
                    ch = self.add(uid, rk, "add_constraint", detail, msg,
                                  constraint=name, constraint_kind=kind)
                    if kind == "check" and mode == "native":
                        adds.append((ch, _g(d, "expression")))
                    continue
                keep.add(j)
                cname = _g(cat[j], "name")
                if mode == "native" and kind in ("check", "foreign_key") and str(cname).lower() in unval:
                    self.add(uid, rk, "validate_constraint", {"name": cname},
                             f"validate {kind} {cname} on {rk}",
                             constraint=name, constraint_kind=kind)
            for j, c in enumerate(cat):
                cname = _g(c, "name")
                if j in warn:
                    self.warnings.append(
                        f"keeping {kind} {cname} on {rk}: the model sets its enforcement to test, "
                        f"but {self.caps.dialect} can't drop it without rebuilding the table, "
                        f"so the database still enforces it")
                elif j not in keep:
                    detail = {"name": cname}
                    if kind == "check":
                        expr = _g(c, "expression")
                        detail["expression"] = expr
                        msg = f"drop check {cname} on {rk}: {expr}"
                        dropped.append((cname, expr))
                    else:
                        msg = f"drop {kind} {cname} on {rk}"
                    self.add(uid, rk, "drop_constraint", detail, msg,
                             constraint=cname, constraint_kind=kind)
        dropped.sort(key=lambda x: x[0] or "")
        for ch, expr in adds:
            new = self.in_list(expr)
            if new is None:
                continue
            for cname, old_expr in dropped:
                if str(cname).lower() in unval:
                    continue
                old = self.in_list(old_expr)
                if old is not None and old[0] == new[0] and all(v in new[1] for v in old[1]):
                    ch.detail["widens"] = cname
                    break

    # indexes ---------------------------------------------------------------
    def indexes(self, e, rk, node):
        uid = e.unique_id
        dix = e.indexes
        cix = node.indexes
        used = set()
        pairs = _pair_by_name([(i, _g(d, "name")) for i, d in enumerate(dix)],
                              [_g(c, "name") for c in cix], used, self.cut, self.cutfold)
        for i, d in enumerate(dix):
            name = _g(d, "name")
            if i in pairs:
                c = cix[pairs[i]]
                if _lower(_g(d, "columns")) == _lower(_g(c, "columns")):
                    continue
                cname = _g(c, "name")
                self.add(uid, rk, "drop_index", {"name": cname}, f"drop index {cname} on {rk}",
                         constraint=cname, constraint_kind="index")
            self.add(uid, rk, "add_index", {}, f"add index {name} on {rk}",
                     constraint=name, constraint_kind="index")
        for j, c in enumerate(cix):
            if j not in used:
                cname = _g(c, "name")
                self.add(uid, rk, "drop_index", {"name": cname}, f"drop index {cname} on {rk}",
                         constraint=cname, constraint_kind="index")

    # grants ----------------------------------------------------------------
    def grants(self, e, rk, prev):
        if not self.caps.grants:
            return

        def pairs(node):
            return {(_g(g, "privilege"), r) for g in node.grants for r in _g(g, "to")}

        want = pairs(e)
        have = pairs(prev) if prev is not None else set()
        for p, r in sorted(want - have):
            self.add(e.unique_id, rk, "grant", {"privilege": p, "role": r},
                     f"grant {p} on {rk} to {r}")
        for p, r in sorted(have - want):
            self.add(e.unique_id, rk, "revoke", {"privilege": p, "role": r},
                     f"revoke {p} on {rk} from {r}")


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    ts = _load("type-system", "type_system", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    return _Differ(manifest, catalog, dialect, modes, previous, ts, mt).run()
