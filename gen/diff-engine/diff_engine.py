"""Diff engine: compares a desired manifest with a catalog and lists classified changes."""

import copy
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from decimal import Decimal

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect

__all__ = ["Change", "ChangeSet", "diff"]

_KIND_ORDER = (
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
)
_RANK = {kind: i for i, kind in enumerate(_KIND_ORDER)}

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

_TYPE_VERB = {"widening": "widen", "narrowing": "narrow", "incompatible": "change type of"}

_AUDIT_TABLES = frozenset(("dmt_audit", "dmt_deploy_lock"))
_DECLARED = ("native", "informational")


@dataclass
class Change:
    kind: str = None
    unique_id: str = None
    relation_key: str = None
    classification: str = None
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


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(init)
    path = os.path.realpath(init if is_pkg else os.path.join(base, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[os.path.dirname(path)] if is_pkg else None
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# Expression helpers


def _read_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _normalized_tree(text, read):
    try:
        tree = sqlglot.parse_one(text, read=read)
    except Exception:
        return None
    while isinstance(tree, exp.Paren):
        tree = tree.this
    for node in list(tree.find_all(exp.Paren)):
        node.replace(node.this)
    for node in list(tree.find_all(exp.Identifier)):
        node.replace(exp.Identifier(this=node.name.lower(), quoted=False))
    return tree


def _text_norm(text):
    out = []
    quoted = False
    for ch in str(text):
        if ch == "'":
            quoted = not quoted
        elif ch == '"' and not quoted:
            continue
        out.append(ch)
    s = "".join("".join(out).lower().split())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _literal(v):
    if isinstance(v, exp.Boolean):
        return ("b", v.this)
    if isinstance(v, exp.Literal):
        return ("s", v.this) if v.is_string else ("n", Decimal(v.this))
    if isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal) and not v.this.is_string:
        return ("n", -Decimal(v.this.this))
    return None


def _both(a, b, same):
    if a is None or b is None:
        return a is None and b is None
    return same(a, b)


def _same_text(a, b):
    return str(a).strip().lower() == str(b).strip().lower()


def _lower(names):
    return [str(n).lower() for n in names]


def _grant_pairs(node):
    return {(_g(g, "privilege"), role) for g in _g(node, "grants") for role in _g(g, "to")}


def _renamed(node, name):
    other = copy.copy(node)
    other.name = name
    return other


def _change(kind, uid, rk, detail, message, *, column=None, constraint=None,
            constraint_kind=None, classification=None):
    return Change(
        kind=kind,
        unique_id=uid,
        relation_key=rk,
        classification=classification or _CLASS[kind],
        column=column,
        constraint=constraint,
        constraint_kind=constraint_kind,
        detail=detail,
        message=message,
    )


def _items(node, extra_checks):
    items = []
    pk = _g(node, "primary_key")
    if pk is not None:
        items.append(("primary_key", pk))
    items += [("unique", k) for k in _g(node, "unique_keys")]
    items += [("foreign_key", k) for k in _g(node, "foreign_keys")]
    items += [("check", k) for k in list(_g(node, "checks")) + list(extra_checks)]
    return items


# ---------------------------------------------------------------------------
# Diff context


class _Ctx:
    def __init__(self, dialect, mt, ts, manifest, modes):
        self.dialect = dialect
        self.mt = mt
        self.ts = ts
        self.nodes = _g(manifest, "nodes")
        self.modes = modes
        caps = _g(dialect, "capabilities")
        self.comments = _g(caps, "comments")
        self.indexes = _g(caps, "indexes")
        self.grants_on = _g(caps, "grants")
        self.constraint_names = _g(caps, "constraint_names")
        self.drop_constraint = _g(caps, "drop_constraint")
        self.max_len = _g(caps, "max_identifier_length")
        name = _g(dialect, "name")
        self.dialect_name = name
        self.phys_key = _g(dialect, "variant") if name == "tsql" else name
        self.read = _read_dialect(name)
        self._trees = {}

    # -- helpers --------------------------------------------------------

    def name_key(self, name):
        return str(name)[: self.max_len].lower()

    def _tree(self, text):
        key = str(text)
        if key not in self._trees:
            self._trees[key] = _normalized_tree(key, self.read)
        return self._trees[key]

    def equiv(self, a, b):
        ta = self._tree(a)
        tb = self._tree(b)
        if ta is None or tb is None:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    def _values(self, text):
        tree = self._tree(text)
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column) or not tree.expressions:
            return None
        values = [_literal(v) for v in tree.expressions]
        if None in values:
            return None
        return tree.this.sql(), frozenset(values)

    def physical(self, node):
        return (_g(node, "physical") or {}).get(self.phys_key) or {}

    # -- entity comparison ------------------------------------------------

    def compare(self, ent, cat, prev_node, uid, rk, changes, warnings):
        mine = []
        self._columns(ent, cat, uid, rk, mine, warnings)
        if self.comments:
            want = _g(ent, "description") or ""
            have = _g(cat, "description") or ""
            if want != have:
                mine.append(_change("alter_table_comment", uid, rk, {"from": have, "to": want},
                                    f"change comment of {rk}"))
        self._constraints(ent, cat, prev_node, uid, rk, mine, warnings)
        if self.indexes:
            self._indexes(ent, cat, uid, rk, mine)
        self.grants(ent, prev_node, uid, rk, mine)
        changes.extend(mine)

    def _columns(self, ent, cat, uid, rk, out, warnings):
        cat_cols = {str(_g(c, "name")).lower(): c for c in _g(cat, "columns")}
        taken = set()
        pending = []
        for col in _g(ent, "columns"):
            low = str(_g(col, "name")).lower()
            if low in cat_cols:
                taken.add(low)
                self._column(col, cat_cols[low], uid, rk, out, warnings)
            else:
                pending.append(col)
        for col in pending:
            name = _g(col, "name")
            old = str(_g(col, "renamed_from") or "").lower()
            if old in cat_cols and old not in taken:
                taken.add(old)
                c = cat_cols[old]
                old_name = _g(c, "name")
                out.append(_change("rename_column", uid, rk, {"from": old_name, "to": name},
                                   f"rename column {rk}.{old_name} to {name}", column=name))
                self._column(col, c, uid, rk, out, warnings)
                continue
            requires = not _g(col, "nullable") and _g(col, "default") is None
            out.append(_change("add_column", uid, rk, {"requires_empty_table": requires},
                               f"add column {rk}.{name}", column=name))
            desc = _g(col, "description")
            if self.comments and desc:
                out.append(_change("alter_column_comment", uid, rk, {"from": "", "to": desc},
                                   f"change comment of {rk}.{name}", column=name))
        for low, c in cat_cols.items():
            if low not in taken:
                name = _g(c, "name")
                out.append(_change("drop_column", uid, rk, {}, f"drop column {rk}.{name}", column=name))

    def _column(self, col, c, uid, rk, out, warnings):
        d = self.dialect
        name = _g(col, "name")
        where = f"{rk}.{name}"
        want = d.normalize_physical(d.render_type(_g(col, "type")))
        physical = (_g(c, "meta") or {}).get("physical_type")
        have = d.normalize_physical(physical if physical is not None else d.render_type(_g(c, "type")))
        if want != have:
            try:
                how = self.ts.classify_change(self.ts.parse_type(_g(c, "type")),
                                              self.ts.parse_type(_g(col, "type")))
            except ValueError:
                how = "incompatible"
            if how != "identical":
                out.append(_change(
                    "alter_column_type", uid, rk,
                    {"from_type": have, "to_type": want, "change": how},
                    f"{_TYPE_VERB[how]} {where} from {have} to {want}",
                    column=name,
                    classification="safe" if how == "widening" else "destructive",
                ))
        nullable = bool(_g(col, "nullable"))
        if nullable != bool(_g(c, "nullable")):
            out.append(_change("alter_column_nullable", uid, rk, {"nullable": nullable},
                               f"make {where} {'nullable' if nullable else 'not null'}", column=name))
        identity = bool(_g(col, "identity"))
        if identity != bool(_g(c, "identity")):
            warnings.append(f"cannot change identity of {where}")
        elif not identity:
            self._default(col, c, uid, rk, where, out)
        if self.comments:
            want_c = _g(col, "description") or ""
            have_c = _g(c, "description") or ""
            if want_c != have_c:
                out.append(_change("alter_column_comment", uid, rk, {"from": have_c, "to": want_c},
                                   f"change comment of {where}", column=name))

    def _default(self, col, c, uid, rk, where, out):
        want = _g(col, "default")
        if _g(col, "default_sql"):
            printed = _g(c, "default_printed")
            have = printed if printed is not None else _g(c, "default")
            same = _both(want, have, self.equiv)
            detail = {"from": have, "to": want, "sql": True}
        else:
            have = _g(c, "default")
            norm = None if want is None else self.dialect.normalize_default(self.dialect.render_default(want))
            same = _both(norm, have, _same_text)
            detail = {"from": have, "to": want}
        if not same:
            out.append(_change("alter_column_default", uid, rk, detail,
                               f"change default of {where} from {have} to {want}",
                               column=_g(col, "name")))

    # -- constraints ------------------------------------------------------

    def _match(self, kind, want, have):
        if kind == "check":
            if self.constraint_names:
                return self.name_key(_g(want, "name")) == self.name_key(_g(have, "name"))
            return self.equiv(_g(want, "expression"), _g(have, "expression"))
        if _lower(_g(want, "columns")) != _lower(_g(have, "columns")):
            return False
        if kind != "foreign_key":
            return True
        ref = self.nodes[_g(want, "ref_unique_id")]
        have_ref = str(_g(have, "ref_unique_id")).removeprefix("table.").lower()
        return (self.mt.relation_key(ref).lower() == have_ref
                and _lower(_g(want, "referenced_columns")) == _lower(_g(have, "referenced_columns")))

    def _add(self, kind, obj, mode, uid, rk):
        name = _g(obj, "name")
        detail = {"mode": mode}
        message = f"add {kind} {name} on {rk}"
        if kind == "check":
            expression = _g(obj, "expression")
            detail["expression"] = expression
            message += f": {expression}"
        return _change("add_constraint", uid, rk, detail, message, constraint=name, constraint_kind=kind)

    def _drop(self, kind, obj, uid, rk):
        name = _g(obj, "name")
        detail = {"name": name}
        message = f"drop {kind} {name} on {rk}"
        if kind == "check":
            expression = _g(obj, "expression")
            detail["expression"] = expression
            message += f": {expression}"
        return _change("drop_constraint", uid, rk, detail, message, constraint=name, constraint_kind=kind)

    def _constraints(self, ent, cat, prev_node, uid, rk, out, warnings):
        emodes = self.modes.get(uid) or {}
        desired = _items(ent, self.dialect.accepted_value_checks(ent))
        catalog = _items(cat, [])
        found = {}
        taken = set()

        def match(accept):
            for i, (kind, obj) in enumerate(desired):
                if not accept(kind, emodes.get(_g(obj, "name"))):
                    continue
                for j, (ckind, cobj) in enumerate(catalog):
                    if j not in taken and ckind == kind and self._match(kind, obj, cobj):
                        found[i] = j
                        taken.add(j)
                        break

        match(lambda kind, mode: mode in _DECLARED)
        kept = set()
        if not self.drop_constraint:
            before = set(taken)
            match(lambda kind, mode: mode == "test" and kind != "foreign_key")
            kept = taken - before

        prev_checks = {}
        if prev_node is not None:
            for k in list(_g(prev_node, "checks")) + list(self.dialect.accepted_value_checks(prev_node)):
                prev_checks[self.name_key(_g(k, "name"))] = _g(k, "expression")

        meta = _g(cat, "meta") or {}
        unvalidated = {str(n).lower() for n in meta.get("unvalidated_constraints", [])}

        for i, (kind, obj) in enumerate(desired):
            name = _g(obj, "name")
            mode = emodes.get(name)
            if mode not in _DECLARED:
                continue
            j = found.get(i)
            if j is None:
                out.append(self._add(kind, obj, mode, uid, rk))
                continue
            cobj = catalog[j][1]
            cname = _g(cobj, "name")
            key = self.name_key(name)
            if (kind == "check" and self.constraint_names and key in prev_checks
                    and not self.equiv(prev_checks[key], _g(obj, "expression"))):
                out.append(self._drop(kind, cobj, uid, rk))
                out.append(self._add(kind, obj, mode, uid, rk))
            elif mode == "native" and kind in ("check", "foreign_key") and str(cname).lower() in unvalidated:
                out.append(_change("validate_constraint", uid, rk, {"name": cname},
                                   f"validate {kind} {cname} on {rk}",
                                   constraint=name, constraint_kind=kind))

        for j, (kind, cobj) in enumerate(catalog):
            if j not in taken:
                out.append(self._drop(kind, cobj, uid, rk))
            elif j in kept:
                warnings.append(
                    f"keeping {kind} {_g(cobj, 'name')} on {rk}: the model sets its enforcement "
                    f"to test, but {self.dialect_name} can't drop it without rebuilding the table, "
                    f"so the database still enforces it"
                )

        drops = sorted(
            (c for c in out
             if c.kind == "drop_constraint" and c.constraint_kind == "check"
             and str(c.constraint).lower() not in unvalidated),
            key=lambda c: c.constraint,
        )
        for c in out:
            if c.kind == "add_constraint" and c.constraint_kind == "check" and c.detail["mode"] == "native":
                new = self._values(c.detail["expression"])
                if new is None:
                    continue
                for d in drops:
                    old = self._values(d.detail["expression"])
                    if old is not None and old[0] == new[0] and old[1] <= new[1]:
                        c.detail["widens"] = d.constraint
                        break

    # -- indexes and grants -------------------------------------------------

    def _indexes(self, ent, cat, uid, rk, out):
        have = {self.name_key(_g(i, "name")): i for i in _g(cat, "indexes")}
        seen = set()
        for idx in _g(ent, "indexes"):
            key = self.name_key(_g(idx, "name"))
            old = have.get(key)
            if old is not None:
                seen.add(key)
                if _lower(_g(idx, "columns")) == _lower(_g(old, "columns")):
                    continue
                self._drop_index(old, uid, rk, out)
            name = _g(idx, "name")
            out.append(_change("add_index", uid, rk, {}, f"add index {name} on {rk}", constraint=name))
        for key, old in have.items():
            if key not in seen:
                self._drop_index(old, uid, rk, out)

    def _drop_index(self, idx, uid, rk, out):
        name = _g(idx, "name")
        out.append(_change("drop_index", uid, rk, {"name": name}, f"drop index {name} on {rk}", constraint=name))

    def grants(self, ent, prev_node, uid, rk, out):
        if not self.grants_on:
            return
        want = _grant_pairs(ent)
        have = set() if prev_node is None else _grant_pairs(prev_node)
        for privilege, role in sorted(want - have):
            out.append(_change("grant", uid, rk, {"privilege": privilege, "role": role},
                               f"grant {privilege} on {rk} to {role}"))
        for privilege, role in sorted(have - want):
            out.append(_change("revoke", uid, rk, {"privilege": privilege, "role": role},
                               f"revoke {privilege} on {rk} from {role}"))


# ---------------------------------------------------------------------------
# Public entry point


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    ts = _load(repo_root, "type-system", "type_system")
    ctx = _Ctx(dialect, mt, ts, manifest, modes)

    cat_by_key = {}
    for node in _g(catalog, "nodes").values():
        if str(_g(node, "name")).lower() not in _AUDIT_TABLES:
            cat_by_key[mt.relation_key(node)] = node

    prev_nodes = {} if previous is None else _g(previous, "nodes")
    prev_keys = {mt.relation_key(n) for n in prev_nodes.values() if _g(n, "resource_type") == "entity"}

    entities = sorted(
        ((mt.relation_key(n), n) for n in ctx.nodes.values() if _g(n, "resource_type") == "entity"),
        key=lambda pair: pair[0],
    )

    changes = []
    warnings = []
    used = set()
    for rk, ent in entities:
        uid = _g(ent, "unique_id")
        key = rk
        cat = cat_by_key.get(rk)
        renamed_from = _g(ent, "renamed_from")
        if cat is None and renamed_from:
            key = mt.relation_key(_renamed(ent, renamed_from))
            cat = cat_by_key.get(key)
            if cat is not None:
                changes.append(_change("rename_table", uid, rk,
                                       {"from": renamed_from, "to": _g(ent, "name")},
                                       f"rename table {key} to {rk}"))
        prev_node = prev_nodes.get(uid)
        if cat is None:
            changes.append(_change("create_table", uid, rk, {}, f"create table {rk}"))
            ctx.grants(ent, None, uid, rk, changes)
            continue
        used.add(key)
        if prev_node is not None and ctx.physical(prev_node) != ctx.physical(ent):
            changes.append(_change("rebuild_table", uid, rk, {"reason": "physical options changed"},
                                   f"rebuild table {rk}: physical options changed"))
            ctx.grants(ent, prev_node, uid, rk, changes)
            continue
        ctx.compare(ent, cat, prev_node, uid, rk, changes, warnings)

    unmanaged = []
    for key in sorted(cat_by_key):
        if key in used:
            continue
        if key in prev_keys:
            changes.append(_change("drop_table", _g(cat_by_key[key], "unique_id"), key, {},
                                   f"drop table {key}"))
        else:
            unmanaged.append(key)

    changes.sort(key=lambda c: (c.relation_key, _RANK[c.kind], c.column or c.constraint or ""))
    return ChangeSet(changes=changes, unmanaged=unmanaged, warnings=warnings)
