"""Diff engine: compares a desired manifest with a catalog and lists every
difference as a classified change."""

import copy
import importlib.util
import re
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect


@dataclass
class Change:
    kind: str
    unique_id: str
    relation_key: str
    classification: str
    column: object = None
    constraint: object = None
    constraint_kind: object = None
    detail: dict = field(default_factory=dict)
    message: str = ""


@dataclass
class ChangeSet:
    changes: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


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
_KIND_RANK = {k: i for i, k in enumerate(KIND_ORDER)}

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

_TYPE_VERBS = {"widening": "widen", "narrowing": "narrow", "incompatible": "change type of"}

_NUM = re.compile(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
_QNUM = re.compile(r"'(" + _NUM.pattern + r")'")


# --------------------------------------------------------------------------
# dependency loading


def _tool_root():
    return next(p.parent for p in Path(__file__).resolve().parents if p.name == "gen")


def _load(repo_root, slug, modname):
    base = Path(repo_root) / "gen" / slug if repo_root is not None else None
    if base is None or not base.is_dir():
        base = _tool_root() / "gen" / slug
    path = base / (modname + ".py")
    locations = None
    if not path.is_file():
        path = base / modname / "__init__.py"
        locations = [str(path.parent)]
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, str(path), submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# --------------------------------------------------------------------------
# expressions


def _read_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except ValueError:
        return None
    return name


def _unparen(tree):
    while tree.find(exp.Paren) is not None:
        tree = tree.transform(lambda n: n.this if isinstance(n, exp.Paren) else n)
    return tree


def _lower_ident(node):
    if isinstance(node, exp.Identifier):
        return exp.Identifier(this=node.name.lower(), quoted=False)
    return node


def _text_norm(text):
    out = []
    in_string = False
    for ch in text:
        if ch == "'":
            in_string = not in_string
        if ch == '"' and not in_string:
            continue
        out.append(ch)
    norm = re.sub(r"\s+", "", "".join(out).lower())
    if norm.startswith("(") and norm.endswith(")"):
        norm = norm[1:-1]
    return norm


def _literal_value(v):
    if isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal) and not v.this.is_string:
        return ("n", -Decimal(v.this.this))
    if isinstance(v, exp.Literal):
        return ("s", v.this) if v.is_string else ("n", Decimal(v.this))
    if isinstance(v, exp.Boolean):
        return ("b", bool(v.this))
    return None


class _Exprs:
    def __init__(self, dialect_name):
        self.read = _read_dialect(dialect_name)
        self.cache = {}

    def _tree(self, text):
        return _unparen(sqlglot.parse_one(text, read=self.read))

    def canon(self, text):
        if text not in self.cache:
            try:
                self.cache[text] = self._tree(text).transform(_lower_ident)
            except Exception:
                self.cache[text] = None
        return self.cache[text]

    def equivalent(self, a, b):
        ta = self.canon(a)
        tb = self.canon(b)
        if ta is None or tb is None:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    def in_list(self, text):
        try:
            tree = self._tree(text)
        except Exception:
            return None
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column):
            return None
        values = set()
        for v in tree.expressions:
            value = _literal_value(v)
            if value is None:
                return None
            values.add(value)
        return tree.this.name.lower(), values

    def widens(self, old, new):
        a = self.in_list(old)
        b = self.in_list(new)
        return a is not None and b is not None and a[0] == b[0] and a[1] <= b[1]


def _both(a, b, equal):
    if a is None or b is None:
        return a is None and b is None
    return equal(a, b)


def _defaults_equal(a, b):
    a = str(a).strip()
    b = str(b).strip()
    quoted = _QNUM.fullmatch(b)
    b_num = quoted.group(1) if quoted else b
    if _NUM.fullmatch(a) and _NUM.fullmatch(b_num):
        return Decimal(a) == Decimal(b_num)
    return a.lower() == b.lower()


def _lower_list(values):
    return [str(v).lower() for v in values]


# --------------------------------------------------------------------------
# the diff


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, ts, mt):
        self.manifest_nodes = _get(manifest, "nodes")
        self.catalog_nodes = _get(catalog, "nodes")
        self.dialect = dialect
        self.modes = modes
        self.prev_nodes = _get(previous, "nodes") if previous is not None else {}
        self.ts = ts
        self.mt = mt
        caps = _get(dialect, "capabilities")
        self.comments = _get(caps, "comments")
        self.grants = _get(caps, "grants")
        self.indexes = _get(caps, "indexes")
        self.constraint_names = _get(caps, "constraint_names")
        self.drop_constraint = _get(caps, "drop_constraint")
        self.max_len = _get(caps, "max_identifier_length")
        self.name = _get(dialect, "name")
        self.physical_key = _get(dialect, "variant") or self.name
        self.exprs = _Exprs(self.name)
        self.warnings = []

    def rk(self, node):
        return self.mt.relation_key(node)

    def name_key(self, name):
        return str(name).lower()[: self.max_len]

    def change(self, kind, uid, key, message, *, column=None, constraint=None,
               constraint_kind=None, detail=None, classification=None):
        return Change(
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

    def physical(self, node):
        return (_get(node, "physical") or {}).get(self.physical_key) or {}

    # -- top level ---------------------------------------------------------

    def run(self):
        cat_by_key = {}
        for node in self.catalog_nodes.values():
            if str(_get(node, "name")).lower() in _AUDIT_TABLES:
                continue
            cat_by_key[self.rk(node).lower()] = node
        prev_keys = {
            self.rk(n).lower()
            for n in self.prev_nodes.values()
            if _get(n, "resource_type") == "entity"
        }

        changes = []
        matched = set()
        for entity in self.manifest_nodes.values():
            if _get(entity, "resource_type") != "entity":
                continue
            changes.extend(self.entity(entity, cat_by_key, matched))

        unmanaged = []
        for k, node in cat_by_key.items():
            if k in matched:
                continue
            key = self.rk(node)
            if k in prev_keys:
                changes.append(self.change(
                    "drop_table", _get(node, "unique_id"), key, f"drop table {key}"))
            else:
                unmanaged.append(key)
        unmanaged.sort()

        changes.sort(key=lambda c: (
            c.relation_key, _KIND_RANK[c.kind], c.column or c.constraint or ""))
        return ChangeSet(changes=changes, unmanaged=unmanaged, warnings=self.warnings)

    def entity(self, entity, cat_by_key, matched):
        uid = _get(entity, "unique_id")
        key = self.rk(entity)
        cat_key = key.lower()
        cat = cat_by_key.get(cat_key)
        changes = []
        renamed_from = _get(entity, "renamed_from")
        if cat is None and renamed_from:
            old = copy.copy(entity)
            old.name = renamed_from
            old_key = self.rk(old)
            cat_key = old_key.lower()
            cat = cat_by_key.get(cat_key)
            if cat is not None:
                changes.append(self.change(
                    "rename_table", uid, key, f"rename table {old_key} to {key}",
                    detail={"from": renamed_from, "to": _get(entity, "name")}))
        prev = self.prev_nodes.get(uid)
        if cat is None:
            changes.append(self.change("create_table", uid, key, f"create table {key}"))
            changes.extend(self.grant_changes(entity, None, uid, key))
            return changes
        matched.add(cat_key)
        if prev is not None and self.physical(prev) != self.physical(entity):
            changes.append(self.change(
                "rebuild_table", uid, key, f"rebuild {key}: physical options changed",
                detail={"reason": "physical options changed"}))
            changes.extend(self.grant_changes(entity, prev, uid, key))
            return changes

        changes.extend(self.columns(entity, cat, uid, key))
        changes.extend(self.constraints(entity, cat, prev, uid, key))
        changes.extend(self.index_changes(entity, cat, uid, key))
        if self.comments:
            want = _get(entity, "description") or ""
            have = _get(cat, "description") or ""
            if want != have:
                changes.append(self.change(
                    "alter_table_comment", uid, key, f"change comment of table {key}",
                    detail={"from": have, "to": want}))
        changes.extend(self.grant_changes(entity, prev, uid, key))
        return changes

    # -- columns -----------------------------------------------------------

    def columns(self, entity, cat, uid, key):
        changes = []
        cat_cols = {}
        for c in _get(cat, "columns"):
            cat_cols.setdefault(str(_get(c, "name")).lower(), c)
        used = set()
        pairs = []
        unmatched = []
        for col in _get(entity, "columns"):
            k = str(_get(col, "name")).lower()
            if k in cat_cols:
                used.add(k)
                pairs.append((col, cat_cols[k]))
            else:
                unmatched.append(col)
        for col in unmatched:
            name = _get(col, "name")
            old = _get(col, "renamed_from")
            k = str(old).lower() if old else None
            if k in cat_cols and k not in used:
                used.add(k)
                cat_col = cat_cols[k]
                old_name = _get(cat_col, "name")
                changes.append(self.change(
                    "rename_column", uid, key,
                    f"rename column {key}.{old_name} to {name}",
                    column=name, detail={"from": old_name, "to": name}))
                pairs.append((col, cat_col))
                continue
            requires_empty = not _get(col, "nullable") and _get(col, "default") is None
            changes.append(self.change(
                "add_column", uid, key, f"add column {key}.{name}",
                column=name, detail={"requires_empty_table": requires_empty}))
            description = _get(col, "description") or ""
            if self.comments and description:
                changes.append(self.change(
                    "alter_column_comment", uid, key, f"change comment of {key}.{name}",
                    column=name, detail={"from": "", "to": description}))
        for c in _get(cat, "columns"):
            name = _get(c, "name")
            if str(name).lower() not in used:
                changes.append(self.change(
                    "drop_column", uid, key, f"drop column {key}.{name}", column=name))
        for desired, actual in pairs:
            changes.extend(self.column_pair(desired, actual, uid, key))
        return changes

    def column_pair(self, d, c, uid, key):
        dialect = self.dialect
        name = _get(d, "name")
        changes = []

        want = dialect.normalize_physical(dialect.render_type(_get(d, "type")))
        physical = (_get(c, "meta") or {}).get("physical_type")
        if physical is not None:
            have = dialect.normalize_physical(physical)
        else:
            have = dialect.normalize_physical(dialect.render_type(_get(c, "type")))
        if want != have:
            try:
                kind = self.ts.classify_change(
                    self.ts.parse_type(_get(c, "type")), self.ts.parse_type(_get(d, "type")))
            except self.ts.TypeParseError:
                kind = "incompatible"
            if kind != "identical":
                changes.append(self.change(
                    "alter_column_type", uid, key,
                    f"{_TYPE_VERBS[kind]} {key}.{name} from {have} to {want}",
                    column=name,
                    classification="safe" if kind == "widening" else "destructive",
                    detail={"from_type": have, "to_type": want, "change": kind}))

        nullable = bool(_get(d, "nullable"))
        if nullable != bool(_get(c, "nullable")):
            changes.append(self.change(
                "alter_column_nullable", uid, key,
                f"set {key}.{name} {'NULL' if nullable else 'NOT NULL'}",
                column=name, detail={"nullable": nullable}))

        d_identity = bool(_get(d, "identity"))
        c_identity = bool(_get(c, "identity"))
        if d_identity != c_identity:
            self.warnings.append(f"cannot change identity of {key}.{name}")
        if not (d_identity or c_identity):
            if _get(d, "default_sql", False):
                to = _get(d, "default")
                printed = _get(c, "default_printed")
                frm = printed if printed is not None else _get(c, "default")
                same = _both(to, frm, lambda a, b: self.exprs.equivalent(str(a), b))
                detail = {"from": frm, "to": to, "sql": True}
            else:
                raw = _get(d, "default")
                to = None if raw is None else dialect.normalize_default(
                    dialect.render_default(str(raw)))
                frm = _get(c, "default")
                same = _both(to, frm, _defaults_equal)
                detail = {"from": frm, "to": to}
            if not same:
                changes.append(self.change(
                    "alter_column_default", uid, key,
                    f"change default of {key}.{name} from {frm} to {to}",
                    column=name, detail=detail))

        if self.comments:
            want_desc = _get(d, "description") or ""
            have_desc = _get(c, "description") or ""
            if want_desc != have_desc:
                changes.append(self.change(
                    "alter_column_comment", uid, key, f"change comment of {key}.{name}",
                    column=name, detail={"from": have_desc, "to": want_desc}))
        return changes

    # -- constraints -------------------------------------------------------

    def desired_ref_key(self, fk):
        node = self.manifest_nodes.get(_get(fk, "ref_unique_id"))
        return self.rk(node).lower() if node is not None else None

    def matches(self, kind, d, c):
        if kind in ("primary_key", "unique"):
            return _lower_list(_get(d, "columns")) == _lower_list(_get(c, "columns"))
        if kind == "foreign_key":
            cat_ref = str(_get(c, "ref_unique_id")).removeprefix("table.").lower()
            return (
                _lower_list(_get(d, "columns")) == _lower_list(_get(c, "columns"))
                and self.desired_ref_key(d) == cat_ref
                and _lower_list(_get(d, "referenced_columns"))
                == _lower_list(_get(c, "referenced_columns"))
            )
        if self.constraint_names:
            return self.name_key(_get(d, "name")) == self.name_key(_get(c, "name"))
        return self.exprs.equivalent(_get(d, "expression"), _get(c, "expression"))

    def find(self, kind, d, pool, used):
        for i, (ckind, c) in enumerate(pool):
            if not used[i] and ckind == kind and self.matches(kind, d, c):
                return i
        return None

    @staticmethod
    def node_constraints(node, dialect_checks):
        out = []
        pk = _get(node, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out.extend(("unique", u) for u in _get(node, "unique_keys"))
        out.extend(("foreign_key", f) for f in _get(node, "foreign_keys"))
        out.extend(("check", c) for c in list(_get(node, "checks")) + list(dialect_checks))
        return out

    def add_change(self, kind, d, mode, uid, key):
        name = _get(d, "name")
        detail = {"mode": mode}
        message = f"add {kind} {name} on {key}"
        if kind == "check":
            expression = _get(d, "expression")
            detail["expression"] = expression
            message = f"add check {name} on {key}: {expression}"
        return self.change("add_constraint", uid, key, message, constraint=name,
                           constraint_kind=kind, detail=detail)

    def drop_change(self, kind, c, uid, key):
        name = _get(c, "name")
        detail = {"name": name}
        message = f"drop {kind} {name} on {key}"
        if kind == "check":
            expression = _get(c, "expression")
            detail["expression"] = expression
            message = f"drop check {name} on {key}: {expression}"
        return self.change("drop_constraint", uid, key, message, constraint=name,
                           constraint_kind=kind, detail=detail)

    def constraints(self, entity, cat, prev, uid, key):
        emodes = self.modes.get(uid, {})
        declared = self.node_constraints(entity, self.dialect.accepted_value_checks(entity))
        pool = self.node_constraints(cat, [])
        used = [False] * len(pool)
        unvalidated = {
            str(n).lower() for n in (_get(cat, "meta") or {}).get("unvalidated_constraints", [])
        }
        prev_checks = {}
        if prev is not None:
            for chk in list(_get(prev, "checks")) + list(self.dialect.accepted_value_checks(prev)):
                prev_checks.setdefault(self.name_key(_get(chk, "name")), chk)

        changes = []
        native_check_adds = []
        for kind, d in declared:
            name = _get(d, "name")
            mode = emodes.get(name)
            if mode not in ("native", "informational"):
                continue
            i = self.find(kind, d, pool, used)
            if i is None:
                add = self.add_change(kind, d, mode, uid, key)
                changes.append(add)
                if kind == "check" and mode == "native":
                    native_check_adds.append(add)
                continue
            used[i] = True
            c = pool[i][1]
            if kind == "check" and self.constraint_names:
                p = prev_checks.get(self.name_key(name))
                if p is not None and not self.exprs.equivalent(
                        _get(p, "expression"), _get(d, "expression")):
                    changes.append(self.drop_change(kind, c, uid, key))
                    add = self.add_change(kind, d, mode, uid, key)
                    changes.append(add)
                    if mode == "native":
                        native_check_adds.append(add)
                    continue
            cat_name = _get(c, "name")
            if (mode == "native" and kind in ("check", "foreign_key")
                    and str(cat_name).lower() in unvalidated):
                changes.append(self.change(
                    "validate_constraint", uid, key,
                    f"validate {kind} {cat_name} on {key}",
                    constraint=name, constraint_kind=kind, detail={"name": cat_name}))

        if not self.drop_constraint:
            kept = []
            for kind, d in declared:
                if kind == "foreign_key" or emodes.get(_get(d, "name")) != "test":
                    continue
                i = self.find(kind, d, pool, used)
                if i is not None:
                    used[i] = True
                    kept.append(i)
            for i in sorted(kept):
                kind, c = pool[i]
                self.warnings.append(
                    f"keeping {kind} {_get(c, 'name')} on {key}: the model sets its "
                    f"enforcement to test, but {self.name} can't drop it without "
                    f"rebuilding the table, so the database still enforces it")

        for i, (kind, c) in enumerate(pool):
            if not used[i]:
                changes.append(self.drop_change(kind, c, uid, key))

        dropped_checks = sorted(
            (ch for ch in changes
             if ch.kind == "drop_constraint" and ch.constraint_kind == "check"),
            key=lambda ch: ch.constraint or "")
        for add in native_check_adds:
            for dropped in dropped_checks:
                if str(dropped.constraint).lower() in unvalidated:
                    continue
                if self.exprs.widens(dropped.detail["expression"], add.detail["expression"]):
                    add.detail["widens"] = dropped.constraint
                    break
        return changes

    # -- indexes -----------------------------------------------------------

    def index_changes(self, entity, cat, uid, key):
        if not self.indexes:
            return []
        changes = []
        cat_idx = {}
        for i in _get(cat, "indexes"):
            cat_idx.setdefault(self.name_key(_get(i, "name")), i)
        desired_keys = set()
        for i in _get(entity, "indexes"):
            name = _get(i, "name")
            k = self.name_key(name)
            desired_keys.add(k)
            c = cat_idx.get(k)
            if c is not None and _lower_list(_get(c, "columns")) == _lower_list(_get(i, "columns")):
                continue
            if c is not None:
                changes.append(self.drop_index(c, uid, key))
            changes.append(self.change(
                "add_index", uid, key, f"add index {name} on {key}", constraint=name))
        for c in _get(cat, "indexes"):
            if self.name_key(_get(c, "name")) not in desired_keys:
                changes.append(self.drop_index(c, uid, key))
        return changes

    def drop_index(self, c, uid, key):
        name = _get(c, "name")
        return self.change("drop_index", uid, key, f"drop index {name} on {key}",
                           constraint=name, detail={"name": name})

    # -- grants ------------------------------------------------------------

    @staticmethod
    def grant_pairs(node):
        return {
            (_get(g, "privilege"), role)
            for g in _get(node, "grants")
            for role in _get(g, "to")
        }

    def grant_changes(self, entity, prev, uid, key):
        if not self.grants:
            return []
        want = self.grant_pairs(entity)
        have = self.grant_pairs(prev) if prev is not None else set()
        changes = [
            self.change("grant", uid, key, f"grant {p} on {key} to {r}",
                        detail={"privilege": p, "role": r})
            for p, r in sorted(want - have)
        ]
        changes.extend(
            self.change("revoke", uid, key, f"revoke {p} on {key} from {r}",
                        detail={"privilege": p, "role": r})
            for p, r in sorted(have - want)
        )
        return changes


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    ts = _load(repo_root, "type-system", "type_system")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    return _Differ(manifest, catalog, dialect, modes, previous, ts, mt).run()
