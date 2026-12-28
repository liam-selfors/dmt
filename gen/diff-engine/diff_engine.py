"""Diff engine: compares a desired manifest with a catalog and lists every
difference as a classified change (comp-diff-engine)."""

import dataclasses
import decimal
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache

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
_ORDER = {k: i for i, k in enumerate(KIND_ORDER)}
_AUDIT = {"dmt_audit", "dmt_deploy_lock"}
_DECLARED = ("native", "informational")
_NUMERIC = re.compile(r"^[+-]?\d+(\.\d+)?([eE][+-]?\d+)?$")
_VERBS = {"widening": "widen", "narrowing": "narrow"}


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
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _lower(names):
    return [n.lower() for n in names or []]


def _with_name(node, name):
    if isinstance(node, dict):
        return dict(node, name=name)
    return dataclasses.replace(node, name=name)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        path = os.path.dirname(path)
    return os.path.dirname(path)


def _load(repo_root, slug, modname):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=None)
def _read(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


@lru_cache(maxsize=None)
def _parsed(text, read):
    try:
        tree = sqlglot.parse_one(text, read=read)
    except Exception:
        return None
    while isinstance(tree, exp.Paren):
        tree = tree.this
    for paren in list(tree.find_all(exp.Paren)):
        paren.replace(paren.this)
    for ident in list(tree.find_all(exp.Identifier)):
        ident.replace(exp.Identifier(this=ident.name.lower(), quoted=False))
    return tree


def _text_norm(text):
    out = []
    quoted = False
    for ch in text:
        if ch == "'":
            quoted = not quoted
        if ch == '"' and not quoted:
            continue
        out.append(ch)
    s = re.sub(r"\s+", "", "".join(out).lower())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _literal(e):
    if isinstance(e, exp.Boolean):
        return ("b", bool(e.this))
    neg = isinstance(e, exp.Neg)
    if neg:
        e = e.this
    if not isinstance(e, exp.Literal):
        return None
    if e.is_string:
        return ("s", e.this)
    value = decimal.Decimal(e.this)
    return ("n", -value if neg else value)


def _in_values(text, read):
    tree = _parsed(text, read)
    if not isinstance(tree, exp.In) or tree.args.get("query") is not None:
        return None
    if not isinstance(tree.this, exp.Column):
        return None
    values = []
    for e in tree.expressions:
        v = _literal(e)
        if v is None:
            return None
        values.append(v)
    return tree.this.name.lower(), values


def _defaults_equal(a, b):
    if a is None or b is None:
        return a is None and b is None
    a = str(a).strip()
    b = str(b).strip()
    if _NUMERIC.match(a):
        inner = b[1:-1] if len(b) >= 2 and b[0] == "'" and b[-1] == "'" else b
        if _NUMERIC.match(inner):
            return decimal.Decimal(a) == decimal.Decimal(inner)
    return a.lower() == b.lower()


def _pair_columns(dnames, cnames):
    result, used = {}, set()
    for fold in (str, str.lower):
        index = {}
        for j, n in enumerate(cnames):
            if j not in used:
                index.setdefault(fold(n), []).append(j)
        for i, n in enumerate(dnames):
            if i in result:
                continue
            for j in index.get(fold(n), ()):
                if j not in used:
                    result[i] = j
                    used.add(j)
                    break
    return result, used


def _pair(dlist, groups, clist, tiers):
    result, used = {}, set()
    for group in groups:
        for tier in tiers:
            for i in group:
                if i in result:
                    continue
                for j, c in enumerate(clist):
                    if j not in used and tier(dlist[i], c):
                        result[i] = j
                        used.add(j)
                        break
    return result


def _pg(index):
    p = _g(index, "postgres")
    if p is None:
        return ("btree", [None] * len(_g(index, "columns") or []))
    return (_g(p, "method").lower(), list(_g(p, "opclass")))


def _grant_pairs(grants):
    return {(_g(g, "privilege"), role) for g in grants or [] for role in _g(g, "to") or []}


def _sort_key(ch):
    return (ch.relation_key, _ORDER[ch.kind], ch.column or ch.constraint or "")


# --------------------------------------------------------------------------
# run


class _Run:
    def __init__(self, manifest, catalog, dialect, modes, previous, mt, ts):
        self.manifest = manifest
        self.mnodes = _g(manifest, "nodes")
        self.catalog = catalog
        self.dialect = dialect
        self.caps = dialect.capabilities
        self.modes = modes
        self.prev_nodes = _g(previous, "nodes") or {}
        self.relation_key = mt.relation_key
        self.ts = ts
        self.read = _read(dialect.name)
        self.limit = _g(self.caps, "max_identifier_length")
        self.physical_key = dialect.variant if dialect.name == "tsql" else dialect.name
        self.changes = []
        self.unmanaged = []
        self.warnings = []

    def cut(self, name):
        return name[: self.limit]

    def parsed(self, text):
        return _parsed(text, self.read)

    def equivalent(self, a, b):
        ta = _parsed(a, self.read)
        tb = _parsed(b, self.read)
        if ta is None or tb is None:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    def in_values(self, text):
        return _in_values(text, self.read)

    def physical(self, node):
        return (_g(node, "physical") or {}).get(self.physical_key) or {}

    def run(self):
        cat_by_key = {}
        for n in _g(self.catalog, "nodes").values():
            if (_g(n, "name") or "").lower() in _AUDIT:
                continue
            cat_by_key[self.relation_key(n).lower()] = n
        entities = [n for n in self.mnodes.values() if _g(n, "resource_type") == "entity"]
        entities.sort(key=lambda n: self.relation_key(n))
        matched = set()
        plan = []
        for e in entities:
            node = cat_by_key.get(self.relation_key(e).lower())
            renamed = False
            old = _g(e, "renamed_from")
            if node is None and old:
                node = cat_by_key.get(self.relation_key(_with_name(e, old)).lower())
                renamed = node is not None
            if node is not None:
                matched.add(self.relation_key(node).lower())
            plan.append((e, node, renamed))
        for e, node, renamed in plan:
            self.changes.extend(_Entity(self, e, node, renamed).run())
        prev_keys = {
            self.relation_key(n).lower()
            for n in self.prev_nodes.values()
            if _g(n, "resource_type") == "entity"
        }
        for key in sorted(cat_by_key):
            if key in matched:
                continue
            n = cat_by_key[key]
            rk = self.relation_key(n)
            if key in prev_keys:
                self.changes.append(Change(
                    "drop_table", _g(n, "unique_id"), rk, "destructive",
                    None, None, None, {}, f"drop table {rk}"))
            else:
                self.unmanaged.append(rk)
        self.changes.sort(key=_sort_key)
        return ChangeSet(self.changes, sorted(self.unmanaged), self.warnings)


class _Entity:
    def __init__(self, run, entity, node, renamed):
        self.r = run
        self.e = entity
        self.node = node
        self.renamed = renamed
        self.uid = _g(entity, "unique_id")
        self.rk = run.relation_key(entity)
        self.prev = run.prev_nodes.get(self.uid)
        self.modes = run.modes.get(self.uid) or {}
        self.out = []
        self._prev_checks = None

    # -- output

    def add(self, kind, classification, message, detail, *, column=None,
            constraint=None, constraint_kind=None):
        self.out.append(Change(kind, self.uid, self.rk, classification, column,
                               constraint, constraint_kind, detail, message))

    def warn(self, text):
        self.r.warnings.append(text)

    # -- main

    def run(self):
        r, e, node = self.r, self.e, self.node
        if node is None:
            self.add("create_table", "additive", f"create table {self.rk}", {})
            self.grants()
            return self.out
        if self.renamed:
            self.add("rename_table", "safe",
                     f"rename table {r.relation_key(node)} to {self.rk}",
                     {"from": _g(e, "renamed_from"), "to": _g(e, "name")})
        if self.prev is not None and r.physical(self.prev) != r.physical(e):
            self.add("rebuild_table", "destructive",
                     f"rebuild table {self.rk}: physical options changed",
                     {"reason": "physical options changed"})
            self.grants()
            return self.out
        meta = _g(node, "meta") or {}
        self.unmodelled = [
            (_g(x, "kind"), _g(x, "name"), _g(x, "reason"))
            for x in _g(meta, "unmodelled") or []
        ]
        self.unvalidated = {n.lower() for n in _g(meta, "unvalidated_constraints") or []}
        self.suppressed = set()
        self.columns()
        if _g(r.caps, "comments"):
            want = _g(e, "description") or ""
            have = _g(node, "description") or ""
            if want != have:
                self.add("alter_table_comment", "safe", f"comment on table {self.rk}",
                         {"from": have, "to": want})
        self.constraints()
        if _g(r.caps, "indexes"):
            self.indexes()
        self.grants()
        self.widens()
        return self.out

    # -- R-DIFF-020 helpers

    def listed(self, kind, name):
        return any(k == kind and n.lower() == name.lower() for k, n, _ in self.unmodelled)

    def prev_checks(self):
        if self._prev_checks is None:
            p = self.prev
            self._prev_checks = [] if p is None else (
                list(_g(p, "checks") or []) + list(self.r.dialect.accepted_value_checks(p)))
        return self._prev_checks

    def prev_has(self, kind, name):
        p = self.prev
        if p is None:
            return False
        if kind == "primary_key":
            return _g(p, "primary_key") is not None
        objs = {
            "column": lambda: _g(p, "columns"),
            "unique": lambda: _g(p, "unique_keys"),
            "foreign_key": lambda: _g(p, "foreign_keys"),
            "check": self.prev_checks,
            "index": lambda: _g(p, "indexes"),
        }[kind]()
        return any((_g(o, "name") or "").lower() == name.lower() for o in objs or [])

    def leave_alone(self, kind, name):
        if self.listed(kind, name) and not self.prev_has(kind, name):
            self.r.unmanaged.append(f"{kind} {name} on {self.rk}")
            return True
        return False

    # -- columns

    def columns(self):
        r = self.r
        dcols = list(_g(self.e, "columns") or [])
        ccols = list(_g(self.node, "columns") or [])
        pairs, used = _pair_columns([_g(c, "name") for c in dcols],
                                    [_g(c, "name") for c in ccols])
        renames = set()
        for i, d in enumerate(dcols):
            old = _g(d, "renamed_from")
            if i in pairs or not old:
                continue
            for j, c in enumerate(ccols):
                if j not in used and _g(c, "name").lower() == old.lower():
                    pairs[i] = j
                    used.add(j)
                    renames.add(i)
                    break
        for i, d in enumerate(dcols):
            name = _g(d, "name")
            if i not in pairs:
                empty = not _g(d, "nullable") and _g(d, "default") is None
                self.add("add_column", "additive", f"add column {self.rk}.{name}",
                         {"requires_empty_table": empty}, column=name)
                desc = _g(d, "description") or ""
                if _g(r.caps, "comments") and desc:
                    self.add("alter_column_comment", "safe",
                             f"comment on column {self.rk}.{name}",
                             {"from": "", "to": desc}, column=name)
                continue
            c = ccols[pairs[i]]
            if i in renames:
                self.add("rename_column", "safe",
                         f"rename column {self.rk}.{_g(c, 'name')} to {name}",
                         {"from": _g(c, "name"), "to": name}, column=name)
            self.column(d, c)
        for j, c in enumerate(ccols):
            cname = _g(c, "name")
            if j not in used and not self.leave_alone("column", cname):
                self.add("drop_column", "destructive", f"drop column {self.rk}.{cname}",
                         {}, column=cname)

    def physical_types(self, d, c):
        dialect = self.r.dialect
        to_type = dialect.normalize_physical(dialect.render_type(_g(d, "type")))
        pt = _g(_g(c, "meta") or {}, "physical_type")
        if pt is not None:
            from_type = dialect.normalize_physical(pt)
        else:
            from_type = dialect.normalize_physical(dialect.render_type(_g(c, "type")))
        return from_type, to_type

    def column(self, d, c):
        r = self.r
        name = _g(d, "name")
        cmeta = _g(c, "meta") or {}
        generated = _g(cmeta, "generated")
        if generated is not None:
            self.warn(f"{self.rk}.{name} is a generated column in the database "
                      f"({generated}); the plan doesn't change it")
        else:
            if _g(cmeta, "enum_type") is not None:
                self.enum(d, c, cmeta)
            else:
                self.col_type(d, c)
            if bool(_g(d, "nullable")) != bool(_g(c, "nullable")):
                state = "nullable" if _g(d, "nullable") else "not null"
                self.add("alter_column_nullable", "safe",
                         f"make {self.rk}.{name} {state}",
                         {"nullable": bool(_g(d, "nullable"))}, column=name)
            self.col_default(d, c)
        if _g(r.caps, "comments"):
            want = _g(d, "description") or ""
            have = _g(c, "description") or ""
            if want != have:
                self.add("alter_column_comment", "safe",
                         f"comment on column {self.rk}.{name}",
                         {"from": have, "to": want}, column=name)

    def col_type(self, d, c):
        from_type, to_type = self.physical_types(d, c)
        if from_type == to_type:
            return
        ts = self.r.ts
        try:
            change = ts.classify_change(ts.parse_type(_g(c, "type")),
                                        ts.parse_type(_g(d, "type")))
        except ValueError:
            change = "incompatible"
        if change == "identical":
            return
        name = _g(d, "name")
        verb = _VERBS.get(change, "change type of")
        self.add("alter_column_type", "safe" if change == "widening" else "destructive",
                 f"{verb} {self.rk}.{name} from {from_type} to {to_type}",
                 {"from_type": from_type, "to_type": to_type, "change": change},
                 column=name)

    def enum(self, d, c, cmeta):
        name = _g(d, "name")
        labels = [str(v) for v in _g(c, "accepted_values") or []]
        values = _g(d, "accepted_values")
        if _g(d, "type") == "string" and values is not None and \
                sorted(str(v) for v in values) == sorted(labels):
            self.suppressed.add(f"ck_{_g(self.e, 'name')}_{name}_values".lower())
            return
        from_type, to_type = self.physical_types(d, c)
        self.add("alter_column_type", "destructive",
                 f"change type of {self.rk}.{name} from {from_type} to {to_type}",
                 {"from_type": from_type, "to_type": to_type, "change": "incompatible"},
                 column=name)
        self.warn(f"{self.rk}.{name} has the enum type {_g(cmeta, 'enum_type')}; the plan "
                  f"keeps it only while the model has type string and accepted_values with "
                  f"exactly its labels ({', '.join(labels)}). To keep the enum, change its "
                  f"labels in the database or the list in the model")

    def col_default(self, d, c):
        name = _g(d, "name")
        d_identity = bool(_g(d, "identity"))
        c_identity = bool(_g(c, "identity"))
        raw = bool(_g(d, "default_sql", False))
        if c_identity and _g(c, "default_printed") is not None and not d_identity and raw:
            self.raw_default(d, c)
        elif d_identity != c_identity:
            self.warn(f"cannot change identity of {self.rk}.{name}")
        elif not d_identity:
            cname = _g(c, "name")
            if _g(d, "default") is None and self.listed("default", cname) \
                    and not self.prev_default(cname):
                self.r.unmanaged.append(f"default {cname} on {self.rk}")
            elif raw:
                self.raw_default(d, c)
            else:
                dialect = self.r.dialect
                value = _g(d, "default")
                want = None if value is None else \
                    dialect.normalize_default(dialect.render_default(str(value)))
                have = _g(c, "default")
                if not _defaults_equal(want, have):
                    self.add("alter_column_default", "safe",
                             f"alter default of {self.rk}.{name}",
                             {"from": have, "to": want}, column=name)

    def raw_default(self, d, c):
        want = _g(d, "default")
        printed = _g(c, "default_printed")
        have = printed if printed is not None else _g(c, "default")
        if want is None or have is None:
            same = want is None and have is None
        else:
            same = self.r.equivalent(want, have)
        if not same:
            self.add("alter_column_default", "safe",
                     f"alter default of {self.rk}.{_g(d, 'name')}",
                     {"from": have, "to": want, "sql": True}, column=_g(d, "name"))

    def prev_default(self, name):
        for col in _g(self.prev, "columns") or []:
            if (_g(col, "name") or "").lower() == name.lower():
                return _g(col, "default") is not None
        return False

    # -- constraints

    def mode(self, k):
        return self.modes.get(_g(k, "name"))

    def add_constraint(self, kind, k, mode):
        name = _g(k, "name")
        detail = {"mode": mode}
        message = f"add {kind} {name} on {self.rk}"
        if kind == "check":
            expression = _g(k, "expression")
            detail["expression"] = expression
            message += f": {expression}"
        self.add("add_constraint", "safe", message, detail,
                 constraint=name, constraint_kind=kind)

    def drop_constraint(self, kind, c):
        name = _g(c, "name")
        detail = {"name": name}
        message = f"drop {kind} {name} on {self.rk}"
        if kind == "check":
            expression = _g(c, "expression")
            detail["expression"] = expression
            message += f": {expression}"
        self.add("drop_constraint", "safe", message, detail,
                 constraint=name, constraint_kind=kind)

    def key_match(self, d, c):
        return _lower(_g(d, "columns")) == _lower(_g(c, "columns"))

    def fk_match(self, d, c):
        r = self.r
        want_ref = r.relation_key(r.mnodes[_g(d, "ref_unique_id")]).lower()
        have_ref = re.sub(r"^table\.", "", _g(c, "ref_unique_id")).lower()
        return (_lower(_g(d, "columns")) == _lower(_g(c, "columns"))
                and want_ref == have_ref
                and _lower(_g(d, "referenced_columns")) == _lower(_g(c, "referenced_columns")))

    def prev_check(self, name):
        cut = self.r.cut
        for p in self.prev_checks():
            if cut(_g(p, "name")).lower() == cut(name).lower():
                return p
        return None

    def reworded(self, d, c):
        p = self.prev_check(_g(d, "name"))
        expression = _g(d, "expression")
        return (p is not None
                and not self.r.equivalent(expression, _g(p, "expression"))
                and not self.r.equivalent(expression, _g(c, "expression")))

    def match_kind(self, kind, dlist, clist, tiers, by_name):
        r = self.r
        native = [i for i, d in enumerate(dlist) if self.mode(d) in _DECLARED]
        test = [i for i, d in enumerate(dlist) if self.mode(d) not in _DECLARED]
        pairs = _pair(dlist, [native, test], clist, tiers)
        kept = []
        for i, d in enumerate(dlist):
            mode = self.mode(d)
            j = pairs.get(i)
            if j is None:
                if mode in _DECLARED and _g(d, "name").lower() not in self.suppressed:
                    self.add_constraint(kind, d, mode)
                continue
            c = clist[j]
            cname = _g(c, "name")
            if mode not in _DECLARED:
                if kind != "foreign_key" and not _g(r.caps, "drop_constraint"):
                    kept.append(j)
                else:
                    self.drop_constraint(kind, c)
            elif by_name and self.reworded(d, c):
                self.drop_constraint(kind, c)
                self.add_constraint(kind, d, mode)
            elif mode == "native" and kind in ("check", "foreign_key") \
                    and cname.lower() in self.unvalidated:
                self.add("validate_constraint", "safe",
                         f"validate {kind} {cname} on {self.rk}", {"name": cname},
                         constraint=_g(d, "name"), constraint_kind=kind)
        for j in sorted(kept):
            self.warn(f"keeping {kind} {_g(clist[j], 'name')} on {self.rk}: the model sets "
                      f"its enforcement to test, but {r.dialect.name} can't drop it without "
                      f"rebuilding the table, so the database still enforces it")
        taken = set(pairs.values())
        return [j for j in range(len(clist)) if j not in taken]

    def constraints(self):
        r, e, node = self.r, self.e, self.node
        pk = _g(e, "primary_key")
        cpk = _g(node, "primary_key")
        kinds = [
            ("primary_key", [pk] if pk is not None else [],
             [cpk] if cpk is not None else [], self.key_match),
            ("unique", list(_g(e, "unique_keys") or []),
             list(_g(node, "unique_keys") or []), self.key_match),
            ("foreign_key", list(_g(e, "foreign_keys") or []),
             list(_g(node, "foreign_keys") or []), self.fk_match),
        ]
        for kind, dlist, clist, pred in kinds:
            tiers = [lambda d, c, p=pred: p(d, c) and _g(d, "name") == _g(c, "name"), pred]
            for j in self.match_kind(kind, dlist, clist, tiers, False):
                c = clist[j]
                if not self.leave_alone(kind, _g(c, "name")):
                    self.drop_constraint(kind, c)

        by_name = bool(_g(r.caps, "constraint_names"))
        dchecks = list(_g(e, "checks") or []) + list(r.dialect.accepted_value_checks(e))
        cchecks = list(_g(node, "checks") or [])
        cut = r.cut
        equiv = [lambda d, c: r.equivalent(_g(d, "expression"), _g(c, "expression"))]
        if by_name:
            tiers = [
                lambda d, c: cut(_g(d, "name")) == cut(_g(c, "name")),
                lambda d, c: cut(_g(d, "name")).lower() == cut(_g(c, "name")).lower(),
            ]
        else:
            tiers = equiv
        bad = []
        for j in self.match_kind("check", dchecks, cchecks, tiers, by_name):
            c = cchecks[j]
            cname = _g(c, "name")
            parses = r.parsed(_g(c, "expression")) is not None
            if not parses and not by_name:
                bad.append(c)
                continue
            if (not parses or self.listed("check", cname)) and not self.prev_has("check", cname):
                self.r.unmanaged.append(f"check {cname} on {self.rk}")
                continue
            self.drop_constraint("check", c)
        if bad:
            prev = self.prev_checks()
            taken = _pair(prev, [range(len(prev))], cchecks, equiv)
            spare = len(prev) - len(taken)
            if spare and len(bad) <= spare:
                for c in bad:
                    self.drop_constraint("check", c)
            else:
                names = sorted(_g(c, "name") for c in bad)
                for n in names:
                    self.r.unmanaged.append(f"check {n} on {self.rk}")
                if spare:
                    self.warn(f"checks {', '.join(names)} on {self.rk} don't parse, and dmt "
                              f"can't tell which of them it deployed; the plan leaves them, "
                              f"so an old check may still be enforced")

    def widens(self):
        r = self.r
        drops = sorted(
            (ch for ch in self.out
             if ch.kind == "drop_constraint" and ch.constraint_kind == "check"
             and ch.constraint.lower() not in self.unvalidated),
            key=_sort_key)
        for ch in self.out:
            if ch.kind != "add_constraint" or ch.constraint_kind != "check" \
                    or ch.detail["mode"] != "native":
                continue
            new = r.in_values(ch.detail["expression"])
            if new is None:
                continue
            for dropped in drops:
                old = r.in_values(dropped.detail["expression"])
                if old is not None and old[0] == new[0] and all(v in new[1] for v in old[1]):
                    ch.detail["widens"] = dropped.constraint
                    break

    # -- indexes

    def indexes(self):
        r = self.r
        cut = r.cut
        dix = list(_g(self.e, "indexes") or [])
        cix = list(_g(self.node, "indexes") or [])
        tiers = [
            lambda d, c: cut(_g(d, "name")) == cut(_g(c, "name")),
            lambda d, c: cut(_g(d, "name")).lower() == cut(_g(c, "name")).lower(),
        ]
        pairs = _pair(dix, [range(len(dix))], cix, tiers)
        listed = [(n, reason) for k, n, reason in self.unmodelled if k == "index"]
        claimed = set()
        for i, d in enumerate(dix):
            name = _g(d, "name")
            j = pairs.get(i)
            if j is None:
                hit = next((x for x in listed if cut(x[0]).lower() == cut(name).lower()), None)
                if hit is not None:
                    claimed.add(hit[0])
                    self.warn(f"index {name} on {self.rk} exists, but {hit[1]}; "
                              f"the plan leaves it as it is")
                else:
                    self.add_index(name, {})
                continue
            c = cix[j]
            pg_differ = _pg(d) != _pg(c)
            if pg_differ or _lower(_g(d, "columns")) != _lower(_g(c, "columns")):
                self.drop_index(_g(c, "name"))
                self.add_index(name, {"rebuild": "index"} if pg_differ else {})
        taken = set(pairs.values())
        for j, c in enumerate(cix):
            if j not in taken:
                self.drop_index(_g(c, "name"))
        for n, _ in listed:
            if n in claimed:
                continue
            if self.prev_has("index", n):
                self.drop_index(n)
            else:
                self.r.unmanaged.append(f"index {n} on {self.rk}")

    def add_index(self, name, detail):
        self.add("add_index", "safe", f"add index {name} on {self.rk}", detail,
                 constraint=name, constraint_kind="index")

    def drop_index(self, name):
        self.add("drop_index", "safe", f"drop index {name} on {self.rk}", {"name": name},
                 constraint=name, constraint_kind="index")

    # -- grants

    def grants(self):
        if not _g(self.r.caps, "grants"):
            return
        want = _grant_pairs(_g(self.e, "grants"))
        had = _grant_pairs(_g(self.prev, "grants"))
        for privilege, role in sorted(want - had):
            self.add("grant", "safe", f"grant {privilege} on {self.rk} to {role}",
                     {"privilege": privilege, "role": role})
        for privilege, role in sorted(had - want):
            self.add("revoke", "safe", f"revoke {privilege} on {self.rk} from {role}",
                     {"privilege": privilege, "role": role})


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    ts = _load(repo_root, "type-system", "type_system")
    return _Run(manifest, catalog, dialect, modes, previous, mt, ts).run()
