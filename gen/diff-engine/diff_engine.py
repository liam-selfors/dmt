"""Diff engine (comp-diff-engine).

Compares a desired manifest with a target's catalog and lists every
difference as a classified change.
"""

import dataclasses
import decimal
import functools
import importlib.util
import os
import re
import sys

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect as _SqlglotDialect


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class Change:
    kind: str = None
    unique_id: str = None
    relation_key: str = None
    classification: str = None
    column: str = None
    constraint: str = None
    constraint_kind: str = None
    detail: dict = dataclasses.field(default_factory=dict)
    message: str = ""


@dataclasses.dataclass
class ChangeSet:
    changes: list = dataclasses.field(default_factory=list)
    unmanaged: list = dataclasses.field(default_factory=list)
    warnings: list = dataclasses.field(default_factory=list)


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
_KIND_INDEX = {k: i for i, k in enumerate(_KIND_ORDER)}

_CLASSES = {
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

_NUMERIC = re.compile(r"^[+-]?\d+(\.\d*)?([eE][+-]?\d+)?$")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        pkg_dir = os.path.join(base, module_name)
        path = os.path.join(pkg_dir, "__init__.py")
        search = [pkg_dir]
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _lower_list(values):
    return [str(v).lower() for v in (values or [])]


def _match_names(dnames, cnames, used, limit):
    """Match desired names to unused catalog names: exact spelling first,
    then case-insensitively; both after cutting to ``limit`` characters."""
    exact = {}
    loose = {}
    for ci, n in enumerate(cnames):
        if ci in used:
            continue
        cut = (n or "")[:limit]
        exact.setdefault(cut, []).append(ci)
        loose.setdefault(cut.lower(), []).append(ci)
    result = {}
    for di, n in enumerate(dnames):
        for ci in exact.get((n or "")[:limit], ()):
            if ci not in used:
                result[di] = ci
                used.add(ci)
                break
    for di, n in enumerate(dnames):
        if di in result:
            continue
        for ci in loose.get((n or "")[:limit].lower(), ()):
            if ci not in used:
                result[di] = ci
                used.add(ci)
                break
    return result


def _match_struct(desired, catalog, used, pred, limit):
    """Structural matching, preferring an exactly spelled name, then a
    case-insensitively equal name, then any structural match."""
    result = {}
    for level in range(3):
        for di, d in enumerate(desired):
            if di in result:
                continue
            dn = (_g(d, "name") or "")[:limit]
            for ci, c in enumerate(catalog):
                if ci in used:
                    continue
                cn = (_g(c, "name") or "")[:limit]
                if level == 0 and dn != cn:
                    continue
                if level == 1 and dn.lower() != cn.lower():
                    continue
                if pred(d, c):
                    result[di] = ci
                    used.add(ci)
                    break
    return result


@functools.lru_cache(maxsize=None)
def _sqlglot_dialect(name):
    try:
        _SqlglotDialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _unparen(tree):
    while isinstance(tree, exp.Paren):
        tree = tree.this
    while True:
        p = tree.find(exp.Paren)
        if p is None:
            return tree
        p.replace(p.this)


@functools.lru_cache(maxsize=None)
def _norm_tree(text, d):
    try:
        tree = sqlglot.parse_one(text, read=d)
    except Exception:
        return None
    tree = _unparen(tree)
    for ident in list(tree.find_all(exp.Identifier)):
        new = exp.Identifier(this=ident.name.lower(), quoted=False)
        if ident is tree:
            tree = new
        else:
            ident.replace(new)
    return tree


def _text_norm(text):
    out = []
    in_string = False
    for ch in text:
        if ch == "'":
            in_string = not in_string
        elif ch == '"' and not in_string:
            continue
        out.append(ch)
    s = re.sub(r"\s+", "", "".join(out).lower())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _equivalent(a, b, d):
    ta = _norm_tree(a, d)
    tb = _norm_tree(b, d)
    if ta is None or tb is None:
        return _text_norm(a) == _text_norm(b)
    return ta == tb


def _literal_value(v):
    if isinstance(v, exp.Boolean):
        return ("b", bool(v.this))
    if isinstance(v, exp.Literal):
        if v.is_string:
            return ("s", v.this)
        return ("n", decimal.Decimal(v.this))
    if isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal) and not v.this.is_string:
        return ("n", -decimal.Decimal(v.this.this))
    return None


def _value_list(text, d):
    tree = _norm_tree(text, d)
    if tree is None or not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column):
        return None
    if tree.args.get("query") or tree.args.get("unnest") or tree.args.get("field"):
        return None
    values = set()
    for v in tree.expressions:
        lit = _literal_value(v)
        if lit is None:
            return None
        values.add(lit)
    return tree.this.name.lower(), values


def _widens(old_expr, new_expr, d):
    old = _value_list(old_expr, d)
    new = _value_list(new_expr, d)
    if old is None or new is None:
        return False
    return old[0] == new[0] and old[1] <= new[1]


def _defaults_equal(desired, catalog):
    if desired is None or catalog is None:
        return desired is None and catalog is None
    ds = str(desired).strip()
    cs = str(catalog).strip()
    if _NUMERIC.match(ds):
        inner = cs
        if len(cs) >= 2 and cs[0] == "'" and cs[-1] == "'":
            inner = cs[1:-1].strip()
        if _NUMERIC.match(inner):
            return decimal.Decimal(ds) == decimal.Decimal(inner)
    return ds.lower() == cs.lower()


def _grant_pairs(node):
    pairs = set()
    for g in _g(node, "grants") or []:
        for role in _g(g, "to") or []:
            pairs.add((_g(g, "privilege"), role))
    return pairs


# ---------------------------------------------------------------------------
# Differ
# ---------------------------------------------------------------------------


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, ts, mt):
        self.dialect = dialect
        self.caps = dialect.capabilities
        self.modes = modes or {}
        self.ts = ts
        self.relation_key = mt.relation_key
        self.mnodes = _g(manifest, "nodes") or {}
        self.cnodes = _g(catalog, "nodes") or {}
        self.prev_nodes = (_g(previous, "nodes") or {}) if previous is not None else {}
        self.limit = _g(self.caps, "max_identifier_length")
        self.sg = _sqlglot_dialect(dialect.name)
        self.changes = []
        self.warnings = []
        self.unmanaged = []

    # -- change construction ------------------------------------------------

    def _add(self, kind, uid, key, *, column=None, constraint=None,
             constraint_kind=None, detail=None, message="", classification=None):
        change = Change(
            kind=kind,
            unique_id=uid,
            relation_key=key,
            classification=classification or _CLASSES[kind],
            column=column,
            constraint=constraint,
            constraint_kind=constraint_kind,
            detail=detail if detail is not None else {},
            message=message,
        )
        self.changes.append(change)
        return change

    def _equiv(self, a, b):
        return _equivalent(a, b, self.sg)

    def _physical(self, node):
        key = self.dialect.name
        if key == "tsql":
            key = self.dialect.variant
        return _g(_g(node, "physical") or {}, key) or {}

    # -- top level ----------------------------------------------------------

    def run(self):
        rk = self.relation_key
        cat_by_key = {}
        for n in self.cnodes.values():
            if str(_g(n, "name") or "").lower() in _AUDIT_TABLES:
                continue
            cat_by_key.setdefault(rk(n), n)

        entities = [n for n in self.mnodes.values() if _g(n, "resource_type") == "entity"]
        entities.sort(key=rk)

        matched = set()
        for e in entities:
            key = rk(e)
            cat = cat_by_key.get(key)
            renamed = False
            if cat is None and _g(e, "renamed_from"):
                old_key = rk(dataclasses.replace(e, name=_g(e, "renamed_from")))
                cat = cat_by_key.get(old_key)
                renamed = cat is not None
            uid = _g(e, "unique_id")
            if cat is None:
                self._add("create_table", uid, key, message=f"create table {key}")
                self._grants(e, self.prev_nodes.get(uid), uid, key)
                continue
            matched.add(rk(cat))
            self._entity(e, cat, renamed, uid, key)

        prev_keys = {
            rk(n) for n in self.prev_nodes.values() if _g(n, "resource_type") == "entity"
        }
        for key, cat in cat_by_key.items():
            if key in matched:
                continue
            if key in prev_keys:
                self._add("drop_table", _g(cat, "unique_id"), key,
                          message=f"drop table {key}")
            else:
                self.unmanaged.append(key)
        self.unmanaged.sort()

        def sort_key(c):
            name = c.column if c.column is not None else c.constraint
            return (c.relation_key, _KIND_INDEX[c.kind], name or "")

        self.changes.sort(key=sort_key)
        return ChangeSet(changes=self.changes, unmanaged=self.unmanaged,
                         warnings=self.warnings)

    def _entity(self, e, cat, renamed, uid, key):
        prev = self.prev_nodes.get(uid)
        if renamed:
            self._add("rename_table", uid, key,
                      detail={"from": _g(e, "renamed_from"), "to": _g(e, "name")},
                      message=f"rename table {self.relation_key(cat)} to {_g(e, 'name')}")
        if prev is not None and self._physical(prev) != self._physical(e):
            self._add("rebuild_table", uid, key,
                      detail={"reason": "physical options changed"},
                      message=f"rebuild table {key}: physical options changed")
            self._grants(e, prev, uid, key)
            return
        self._columns(e, cat, uid, key)
        if _g(self.caps, "comments"):
            dd = _g(e, "description") or ""
            cd = _g(cat, "description") or ""
            if dd != cd:
                self._add("alter_table_comment", uid, key,
                          detail={"from": cd, "to": dd},
                          message=f"change comment of table {key}")
        self._constraints(e, cat, prev, uid, key)
        if _g(self.caps, "indexes"):
            self._indexes(e, cat, uid, key)
        self._grants(e, prev, uid, key)

    # -- columns ------------------------------------------------------------

    def _columns(self, e, cat, uid, key):
        dcols = list(_g(e, "columns") or [])
        ccols = list(_g(cat, "columns") or [])
        cnames = [_g(c, "name") for c in ccols]
        used = set()
        match = _match_names([_g(c, "name") for c in dcols], cnames, used, None)
        pending = [i for i in range(len(dcols))
                   if i not in match and _g(dcols[i], "renamed_from")]
        renames = _match_names([_g(dcols[i], "renamed_from") for i in pending],
                               cnames, used, None)
        for j, ci in renames.items():
            di = pending[j]
            match[di] = ci
            new = _g(dcols[di], "name")
            old = cnames[ci]
            self._add("rename_column", uid, key, column=new,
                      detail={"from": old, "to": new},
                      message=f"rename column {key}.{old} to {new}")
        for di, dc in enumerate(dcols):
            if di in match:
                self._column(dc, ccols[match[di]], uid, key)
                continue
            name = _g(dc, "name")
            requires_empty = (not _g(dc, "nullable")) and _g(dc, "default") is None
            self._add("add_column", uid, key, column=name,
                      detail={"requires_empty_table": requires_empty},
                      message=f"add column {key}.{name}")
            desc = _g(dc, "description") or ""
            if _g(self.caps, "comments") and desc:
                self._add("alter_column_comment", uid, key, column=name,
                          detail={"from": "", "to": desc},
                          message=f"change comment of {key}.{name}")
        for ci, cc in enumerate(ccols):
            if ci not in used:
                name = cnames[ci]
                self._add("drop_column", uid, key, column=name,
                          message=f"drop column {key}.{name}")

    def _column(self, dc, cc, uid, key):
        d = self.dialect
        name = _g(dc, "name")
        where = f"{key}.{name}"

        to_type = d.normalize_physical(d.render_type(_g(dc, "type")))
        physical = _g(_g(cc, "meta") or {}, "physical_type")
        if physical is not None:
            from_type = d.normalize_physical(physical)
        else:
            from_type = d.normalize_physical(d.render_type(_g(cc, "type")))
        if to_type != from_type:
            new_t = self.ts.parse_type(_g(dc, "type"))
            try:
                old_t = self.ts.parse_type(_g(cc, "type"))
            except ValueError:
                change = "incompatible"
            else:
                change = self.ts.classify_change(old_t, new_t)
            if change != "identical":
                verb = {"widening": "widen", "narrowing": "narrow"}.get(change, "change type of")
                self._add("alter_column_type", uid, key, column=name,
                          classification="safe" if change == "widening" else "destructive",
                          detail={"from_type": from_type, "to_type": to_type,
                                  "change": change},
                          message=f"{verb} {where} from {from_type} to {to_type}")

        if bool(_g(dc, "nullable")) != bool(_g(cc, "nullable")):
            nullable = bool(_g(dc, "nullable"))
            self._add("alter_column_nullable", uid, key, column=name,
                      detail={"nullable": nullable},
                      message=f"make {where} {'nullable' if nullable else 'not null'}")

        d_ident = bool(_g(dc, "identity"))
        c_ident = bool(_g(cc, "identity"))
        if d_ident != c_ident:
            self.warnings.append(f"cannot change identity of {where}")
        elif not d_ident:
            self._default(dc, cc, uid, key, name, where)

        if _g(self.caps, "comments"):
            dd = _g(dc, "description") or ""
            cd = _g(cc, "description") or ""
            if dd != cd:
                self._add("alter_column_comment", uid, key, column=name,
                          detail={"from": cd, "to": dd},
                          message=f"change comment of {where}")

    def _default(self, dc, cc, uid, key, name, where):
        if _g(dc, "default_sql"):
            dtext = _g(dc, "default")
            ctext = _g(cc, "default_printed")
            if ctext is None:
                ctext = _g(cc, "default")
            if dtext is None or ctext is None:
                equal = dtext is None and ctext is None
            else:
                equal = self._equiv(str(dtext), str(ctext))
            if not equal:
                self._add("alter_column_default", uid, key, column=name,
                          detail={"from": ctext, "to": dtext, "sql": True},
                          message=f"change default of {where} from {ctext} to {dtext}")
            return
        raw = _g(dc, "default")
        desired = None
        if raw is not None:
            desired = self.dialect.normalize_default(self.dialect.render_default(raw))
        current = _g(cc, "default")
        if not _defaults_equal(desired, current):
            self._add("alter_column_default", uid, key, column=name,
                      detail={"from": current, "to": desired},
                      message=f"change default of {where} from {current} to {desired}")

    # -- constraints --------------------------------------------------------

    def _key_pred(self, d, c):
        return _lower_list(_g(d, "columns")) == _lower_list(_g(c, "columns"))

    def _fk_pred(self, d, c):
        if _lower_list(_g(d, "columns")) != _lower_list(_g(c, "columns")):
            return False
        if _lower_list(_g(d, "referenced_columns")) != _lower_list(_g(c, "referenced_columns")):
            return False
        ref_node = self.mnodes.get(_g(d, "ref_unique_id"))
        d_ref = self.relation_key(ref_node).lower() if ref_node is not None else None
        c_ref = str(_g(c, "ref_unique_id") or "").removeprefix("table.").lower()
        return d_ref == c_ref

    def _check_pred(self, d, c):
        return self._equiv(_g(d, "expression"), _g(c, "expression"))

    def _match(self, kind, desired, catalog, used, pred):
        if kind == "check" and _g(self.caps, "constraint_names"):
            return _match_names([_g(x, "name") for x in desired],
                                [_g(x, "name") for x in catalog], used, self.limit)
        return _match_struct(desired, catalog, used, pred, self.limit)

    def _constraints(self, e, cat, prev, uid, key):
        emodes = self.modes.get(uid) or {}
        meta = _g(cat, "meta") or {}
        unvalidated = {str(n).lower() for n in (_g(meta, "unvalidated_constraints") or [])}
        dpk = _g(e, "primary_key")
        cpk = _g(cat, "primary_key")
        dchecks = list(_g(e, "checks") or []) + list(self.dialect.accepted_value_checks(e))
        groups = [
            ("primary_key", [dpk] if dpk is not None else [],
             [cpk] if cpk is not None else [], self._key_pred),
            ("unique", list(_g(e, "unique_keys") or []),
             list(_g(cat, "unique_keys") or []), self._key_pred),
            ("foreign_key", list(_g(e, "foreign_keys") or []),
             list(_g(cat, "foreign_keys") or []), self._fk_pred),
            ("check", dchecks, list(_g(cat, "checks") or []), self._check_pred),
        ]
        keep_test = not _g(self.caps, "drop_constraint")
        dropped_checks = []
        native_check_adds = []

        for kind, desired, catalog, pred in groups:
            used = set()
            primary = [x for x in desired
                       if emodes.get(_g(x, "name")) in ("native", "informational")]
            pmatch = self._match(kind, primary, catalog, used, pred)
            kept = set()
            if keep_test and kind != "foreign_key":
                tests = [x for x in desired if emodes.get(_g(x, "name")) == "test"]
                kept = set(self._match(kind, tests, catalog, used, pred).values())

            redo = set()
            if kind == "check" and _g(self.caps, "constraint_names") and prev is not None:
                prev_exprs = {}
                prev_checks = (list(_g(prev, "checks") or [])
                               + list(self.dialect.accepted_value_checks(prev)))
                for pc in prev_checks:
                    prev_exprs.setdefault(str(_g(pc, "name") or "").lower(),
                                          _g(pc, "expression"))
                for di, ci in pmatch.items():
                    lname = str(_g(primary[di], "name") or "").lower()
                    if lname in prev_exprs and not self._equiv(
                            prev_exprs[lname], _g(primary[di], "expression")):
                        redo.add(di)
                        used.discard(ci)

            for ci, c in enumerate(catalog):
                if ci in used:
                    continue
                cname = _g(c, "name")
                if kind == "check":
                    cexpr = _g(c, "expression")
                    self._add("drop_constraint", uid, key, constraint=cname,
                              constraint_kind=kind,
                              detail={"name": cname, "expression": cexpr},
                              message=f"drop check {cname} on {key}: {cexpr}")
                    dropped_checks.append(c)
                else:
                    self._add("drop_constraint", uid, key, constraint=cname,
                              constraint_kind=kind, detail={"name": cname},
                              message=f"drop {kind} {cname} on {key}")

            for ci in sorted(kept):
                cname = _g(catalog[ci], "name")
                self.warnings.append(
                    f"keeping {kind} {cname} on {key}: the model sets its enforcement "
                    f"to test, but {self.dialect.name} can't drop it without rebuilding "
                    f"the table, so the database still enforces it"
                )

            for di, x in enumerate(primary):
                name = _g(x, "name")
                mode = emodes.get(name)
                if di in pmatch and di not in redo:
                    cname = _g(catalog[pmatch[di]], "name")
                    if (kind in ("check", "foreign_key") and mode == "native"
                            and str(cname).lower() in unvalidated):
                        self._add("validate_constraint", uid, key, constraint=name,
                                  constraint_kind=kind, detail={"name": cname},
                                  message=f"validate {kind} {cname} on {key}")
                    continue
                if kind == "check":
                    expr = _g(x, "expression")
                    change = self._add("add_constraint", uid, key, constraint=name,
                                       constraint_kind=kind,
                                       detail={"mode": mode, "expression": expr},
                                       message=f"add check {name} on {key}: {expr}")
                    if mode == "native":
                        native_check_adds.append(change)
                else:
                    self._add("add_constraint", uid, key, constraint=name,
                              constraint_kind=kind, detail={"mode": mode},
                              message=f"add {kind} {name} on {key}")

        candidates = [c for c in dropped_checks
                      if str(_g(c, "name")).lower() not in unvalidated]
        candidates.sort(key=lambda c: _g(c, "name") or "")
        for change in native_check_adds:
            for c in candidates:
                if _widens(_g(c, "expression"), change.detail["expression"], self.sg):
                    change.detail["widens"] = _g(c, "name")
                    break

    # -- indexes ------------------------------------------------------------

    def _pg(self, index):
        p = _g(index, "postgres")
        if p is None:
            return ("btree", [None] * len(_g(index, "columns") or []))
        return (str(_g(p, "method")).lower(), list(_g(p, "opclass") or []))

    def _indexes(self, e, cat, uid, key):
        dix = list(_g(e, "indexes") or [])
        cix = list(_g(cat, "indexes") or [])
        used = set()
        match = _match_names([_g(i, "name") for i in dix],
                             [_g(i, "name") for i in cix], used, self.limit)
        for di, d in enumerate(dix):
            name = _g(d, "name")
            detail = {}
            if di in match:
                c = cix[match[di]]
                pg_differs = self._pg(d) != self._pg(c)
                if (_lower_list(_g(d, "columns")) == _lower_list(_g(c, "columns"))
                        and not pg_differs):
                    continue
                self._drop_index(c, uid, key)
                if pg_differs:
                    detail = {"rebuild": "index"}
            self._add("add_index", uid, key, constraint=name, constraint_kind="index",
                      detail=detail, message=f"add index {name} on {key}")
        for ci, c in enumerate(cix):
            if ci not in used:
                self._drop_index(c, uid, key)

    def _drop_index(self, c, uid, key):
        cname = _g(c, "name")
        self._add("drop_index", uid, key, constraint=cname, constraint_kind="index",
                  detail={"name": cname}, message=f"drop index {cname} on {key}")

    # -- grants -------------------------------------------------------------

    def _grants(self, e, prev, uid, key):
        if not _g(self.caps, "grants"):
            return
        want = _grant_pairs(e)
        have = _grant_pairs(prev) if prev is not None else set()
        for priv, role in sorted(want - have):
            self._add("grant", uid, key, detail={"privilege": priv, "role": role},
                      message=f"grant {priv} on {key} to {role}")
        for priv, role in sorted(have - want):
            self._add("revoke", uid, key, detail={"privilege": priv, "role": role},
                      message=f"revoke {priv} on {key} from {role}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    ts = _load("type-system", "type_system", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    return _Differ(manifest, catalog, dialect, modes, previous, ts, mt).run()
