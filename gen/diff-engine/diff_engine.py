"""Diff engine: compares a desired manifest with a target's catalog and
lists every difference as a classified change."""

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

_TYPE_VERBS = {"widening": "widen", "narrowing": "narrow", "incompatible": "change type of"}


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


# --------------------------------------------------------------------------
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(cur) != "gen" and os.path.dirname(cur) != cur:
        cur = os.path.dirname(cur)
    return os.path.dirname(cur)


def _load_dep(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    path = flat if os.path.isfile(flat) else os.path.join(base, modname, "__init__.py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    kwargs = {} if path == flat else {"submodule_search_locations": [os.path.dirname(path)]}
    spec = importlib.util.spec_from_file_location(modname, path, **kwargs)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _lc(cols):
    return [str(c).lower() for c in (cols or [])]


def _with_name(node, name):
    if isinstance(node, dict):
        new = dict(node)
        new["name"] = name
        return new
    new = copy.copy(node)
    new.name = name
    return new


def _cmp_default(value):
    return None if value is None else str(value).strip().lower()


def _sqlglot_dialect(name):
    try:
        _SqlglotDialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _strip(node, identifiers):
    """Replace every Paren by what it encloses (and, when `identifiers`,
    every Identifier by an unquoted lower-cased one), at any depth."""
    while isinstance(node, exp.Paren):
        node = node.this
    if identifiers and isinstance(node, exp.Identifier):
        return exp.Identifier(this=node.name.lower(), quoted=False)
    for key, val in list(node.args.items()):
        if isinstance(val, exp.Expression):
            node.set(key, _strip(val, identifiers))
        elif isinstance(val, list):
            node.set(
                key,
                [_strip(v, identifiers) if isinstance(v, exp.Expression) else v for v in val],
            )
    return node


def _text_norm(text):
    out = []
    in_string = False
    for ch in str(text):
        if ch == "'":
            in_string = not in_string
        elif ch == '"' and not in_string:
            continue
        out.append(ch)
    t = re.sub(r"\s+", "", "".join(out).lower())
    if t.startswith("(") and t.endswith(")"):
        depth = 0
        for i, ch in enumerate(t):
            depth += 1 if ch == "(" else -1 if ch == ")" else 0
            if depth == 0:
                break
        if i == len(t) - 1:
            t = t[1:-1]
    return t


def _literal_key(v):
    if isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal) and v.this.is_number:
        return ("n", -Decimal(v.this.this))
    if isinstance(v, exp.Literal):
        if v.is_string:
            return ("s", v.this)
        return ("n", Decimal(v.this))
    if isinstance(v, exp.Boolean):
        return ("b", bool(v.this))
    return None


# --------------------------------------------------------------------------
# differ


class _Differ:
    def __init__(self, mt, ts, manifest, catalog, dialect, modes, previous):
        self.rk = mt.relation_key
        self.ts = ts
        self.manifest = manifest
        self.catalog = catalog
        self.dialect = dialect
        self.modes = modes or {}
        self.caps = dialect.capabilities
        self.maxlen = _g(self.caps, "max_identifier_length")
        self.constraint_names = _g(self.caps, "constraint_names")
        self.drop_constraint_ok = _g(self.caps, "drop_constraint")
        name = dialect.name
        self.sgd = _sqlglot_dialect(name)
        self.phys_key = _g(dialect, "variant") if name == "tsql" else name
        self.manifest_nodes = _g(manifest, "nodes") or {}
        self.prev_nodes = (_g(previous, "nodes") or {}) if previous is not None else {}
        self.changes = []
        self.warnings = []
        self.unvalidated = {}
        self._canon_cache = {}

    # ---- primitives

    def _nk(self, name):
        return str(name)[: self.maxlen].lower()

    def _add(self, kind, uid, rk, message, column=None, constraint=None,
             constraint_kind=None, detail=None, classification=None):
        self.changes.append(Change(
            kind=kind,
            unique_id=uid,
            relation_key=rk,
            classification=classification or _CLASS[kind],
            column=column,
            constraint=constraint,
            constraint_kind=constraint_kind,
            detail=detail if detail is not None else {},
            message=message,
        ))

    def _canon(self, text):
        tree = sqlglot.parse_one(text, read=self.sgd)
        return _strip(tree, True)

    def _equiv(self, a, b):
        try:
            ta = self._canon(a)
            tb = self._canon(b)
        except Exception:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    def _value_list(self, text):
        try:
            tree = sqlglot.parse_one(text, read=self.sgd)
        except Exception:
            return None
        tree = _strip(tree, False)
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column):
            return None
        if tree.args.get("query") or tree.args.get("unnest") or tree.args.get("field"):
            return None
        values = set()
        for v in tree.expressions:
            key = _literal_key(v)
            if key is None:
                return None
            values.add(key)
        return tree.this.name.lower(), values

    def _phys(self, node):
        return (_g(node, "physical") or {}).get(self.phys_key) or {}

    # ---- top level

    def run(self):
        cat_by_key = {}
        for node in (_g(self.catalog, "nodes") or {}).values():
            if str(_g(node, "name") or "").lower() in _AUDIT_TABLES:
                continue
            cat_by_key[self.rk(node).lower()] = node

        matched = set()
        for ent in self.manifest_nodes.values():
            if _g(ent, "resource_type") != "entity":
                continue
            uid = _g(ent, "unique_id")
            key = self.rk(ent)
            cnode = cat_by_key.get(key.lower())
            renamed_from = _g(ent, "renamed_from")
            renamed = False
            if cnode is None and renamed_from:
                cnode = cat_by_key.get(self.rk(_with_name(ent, renamed_from)).lower())
                renamed = cnode is not None
            if cnode is None:
                self._add("create_table", uid, key, f"create table {key}")
                self._grants(ent, key)
                continue
            matched.add(self.rk(cnode).lower())
            if renamed:
                self._add("rename_table", uid, key,
                          f"rename table {self.rk(cnode)} to {key}",
                          detail={"from": renamed_from, "to": _g(ent, "name")})
            self._entity(ent, cnode, key)

        prev_keys = {
            self.rk(n).lower()
            for n in self.prev_nodes.values()
            if _g(n, "resource_type") == "entity"
        }
        unmanaged = []
        for k, cnode in cat_by_key.items():
            if k in matched:
                continue
            ckey = self.rk(cnode)
            if k in prev_keys:
                self._add("drop_table", _g(cnode, "unique_id"), ckey, f"drop table {ckey}")
            else:
                unmanaged.append(ckey)
        unmanaged.sort()

        self.changes.sort(key=lambda c: (
            c.relation_key, _KIND_INDEX[c.kind], c.column or c.constraint or ""))
        self._widens()
        return ChangeSet(changes=self.changes, unmanaged=unmanaged, warnings=self.warnings)

    # ---- per entity

    def _entity(self, ent, cnode, key):
        uid = _g(ent, "unique_id")
        prev = self.prev_nodes.get(uid)
        if prev is not None and self._phys(prev) != self._phys(ent):
            self._add("rebuild_table", uid, key, f"rebuild table {key}: physical options changed",
                      detail={"reason": "physical options changed"})
            self._grants(ent, key)
            return
        self._columns(ent, cnode, key)
        if _g(self.caps, "comments"):
            d_desc = _g(ent, "description") or ""
            c_desc = _g(cnode, "description") or ""
            if d_desc != c_desc:
                self._add("alter_table_comment", uid, key, f"change comment of table {key}",
                          detail={"from": c_desc, "to": d_desc})
        self._constraints(ent, cnode, key, prev)
        if _g(self.caps, "indexes"):
            self._indexes(ent, cnode, key)
        self._grants(ent, key)

    def _columns(self, ent, cnode, key):
        uid = _g(ent, "unique_id")
        cat_cols = {}
        for cc in _g(cnode, "columns") or []:
            cat_cols.setdefault(str(_g(cc, "name")).lower(), cc)
        taken = set()
        pairs = {}
        desired = list(_g(ent, "columns") or [])
        for i, dc in enumerate(desired):
            lname = str(_g(dc, "name")).lower()
            if lname in cat_cols and lname not in taken:
                taken.add(lname)
                pairs[i] = cat_cols[lname]
        for i, dc in enumerate(desired):
            if i in pairs:
                continue
            old = _g(dc, "renamed_from")
            lold = str(old).lower() if old else None
            name = _g(dc, "name")
            if lold in cat_cols and lold not in taken:
                taken.add(lold)
                pairs[i] = cat_cols[lold]
                self._add("rename_column", uid, key,
                          f"rename column {key}.{old} to {name}",
                          column=name, detail={"from": old, "to": name})
                continue
            requires_empty = (not _g(dc, "nullable")) and _g(dc, "default") is None
            self._add("add_column", uid, key, f"add column {key}.{name}", column=name,
                      detail={"requires_empty_table": bool(requires_empty)})
        for lname, cc in cat_cols.items():
            if lname not in taken:
                cname = _g(cc, "name")
                self._add("drop_column", uid, key, f"drop column {key}.{cname}", column=cname)
        for i, dc in enumerate(desired):
            if i in pairs:
                self._compare_column(uid, key, dc, pairs[i])

    def _compare_column(self, uid, key, dc, cc):
        d = self.dialect
        name = _g(dc, "name")
        # type
        to_type = d.normalize_physical(d.render_type(_g(dc, "type")))
        phys = (_g(cc, "meta") or {}).get("physical_type")
        if phys is None:
            from_type = d.normalize_physical(d.render_type(_g(cc, "type")))
        else:
            from_type = d.normalize_physical(phys)
        if from_type != to_type:
            try:
                old = self.ts.parse_type(_g(cc, "type"))
            except Exception:
                change = "incompatible"
            else:
                change = self.ts.classify_change(old, self.ts.parse_type(_g(dc, "type")))
            if change != "identical":
                self._add("alter_column_type", uid, key,
                          f"{_TYPE_VERBS[change]} {key}.{name} from {from_type} to {to_type}",
                          column=name,
                          detail={"from_type": from_type, "to_type": to_type, "change": change},
                          classification="safe" if change == "widening" else "destructive")
        # nullability
        d_null = bool(_g(dc, "nullable"))
        if d_null != bool(_g(cc, "nullable")):
            self._add("alter_column_nullable", uid, key,
                      f"make {key}.{name} {'nullable' if d_null else 'not null'}",
                      column=name, detail={"nullable": d_null})
        # identity / default
        d_ident = bool(_g(dc, "identity"))
        c_ident = bool(_g(cc, "identity"))
        if d_ident != c_ident:
            self.warnings.append(f"cannot change identity of {key}.{name}")
        elif not d_ident:
            raw = _g(dc, "default")
            d_def = None if raw is None else d.normalize_default(d.render_default(str(raw)))
            c_def = _g(cc, "default")
            if _cmp_default(d_def) != _cmp_default(c_def):
                self._add("alter_column_default", uid, key,
                          f"change default of {key}.{name} from {c_def} to {d_def}",
                          column=name, detail={"from": c_def, "to": d_def})
        # comment
        if _g(self.caps, "comments"):
            d_desc = _g(dc, "description") or ""
            c_desc = _g(cc, "description") or ""
            if d_desc != c_desc:
                self._add("alter_column_comment", uid, key, f"change comment of {key}.{name}",
                          column=name, detail={"from": c_desc, "to": d_desc})

    # ---- constraints

    def _constraint_list(self, node):
        out = []
        pk = _g(node, "primary_key")
        if pk is not None:
            out.append(("primary_key", pk))
        out.extend(("unique", u) for u in _g(node, "unique_keys") or [])
        out.extend(("foreign_key", f) for f in _g(node, "foreign_keys") or [])
        out.extend(("check", c) for c in _g(node, "checks") or [])
        return out

    def _match(self, kind, d, c):
        if kind == "check":
            if self.constraint_names:
                return self._nk(_g(d, "name")) == self._nk(_g(c, "name"))
            return self._equiv(_g(d, "expression"), _g(c, "expression"))
        if _lc(_g(d, "columns")) != _lc(_g(c, "columns")):
            return False
        if kind == "foreign_key":
            d_ref = self.rk(self.manifest_nodes[_g(d, "ref_unique_id")]).lower()
            c_ref = str(_g(c, "ref_unique_id")).removeprefix("table.").lower()
            return d_ref == c_ref and _lc(_g(d, "referenced_columns")) == _lc(
                _g(c, "referenced_columns"))
        return True

    def _constraints(self, ent, cnode, key, prev):
        uid = _g(ent, "unique_id")
        emodes = self.modes.get(uid) or {}
        desired = self._constraint_list(ent)
        desired.extend(("check", c) for c in self.dialect.accepted_value_checks(ent) or [])
        cat_entries = [{"kind": k, "obj": c, "taken": False}
                       for k, c in self._constraint_list(cnode)]
        unvalidated = {str(n).lower()
                       for n in (_g(cnode, "meta") or {}).get("unvalidated_constraints") or []}
        self.unvalidated[uid] = unvalidated

        prev_checks = {}
        if prev is not None:
            prev_list = list(_g(prev, "checks") or [])
            prev_list.extend(self.dialect.accepted_value_checks(prev) or [])
            for pc in prev_list:
                prev_checks.setdefault(self._nk(_g(pc, "name")), _g(pc, "expression"))

        pairs = []
        for phase in (("native", "informational"), ("test",)):
            for kind, d in desired:
                mode = emodes.get(_g(d, "name"))
                if mode not in phase:
                    continue
                if mode == "test" and self.drop_constraint_ok:
                    continue
                hit = None
                for ce in cat_entries:
                    if ce["kind"] == kind and not ce["taken"] and self._match(kind, d, ce["obj"]):
                        hit = ce
                        break
                if hit is not None:
                    hit["taken"] = True
                if mode != "test":
                    pairs.append((kind, d, mode, hit))

        for kind, d, mode, hit in pairs:
            if hit is None:
                self._add_constraint(uid, key, kind, d, mode)
                continue
            if kind == "check" and self.constraint_names:
                nk = self._nk(_g(d, "name"))
                if nk in prev_checks and not self._equiv(prev_checks[nk], _g(d, "expression")):
                    hit["taken"] = False
                    self._add_constraint(uid, key, kind, d, mode)
                    continue
            cname = _g(hit["obj"], "name")
            if (kind in ("check", "foreign_key") and mode == "native"
                    and str(cname).lower() in unvalidated):
                self._add("validate_constraint", uid, key,
                          f"validate {kind} {cname} on {key}",
                          constraint=_g(d, "name"), constraint_kind=kind,
                          detail={"name": cname})

        for ce in cat_entries:
            if not ce["taken"]:
                kind = ce["kind"]
                cname = _g(ce["obj"], "name")
                detail = {"name": cname}
                message = f"drop {kind} {cname} on {key}"
                if kind == "check":
                    expression = _g(ce["obj"], "expression")
                    detail["expression"] = expression
                    message = f"{message}: {expression}"
                self._add("drop_constraint", uid, key, message, constraint=cname,
                          constraint_kind=kind, detail=detail)

    def _add_constraint(self, uid, key, kind, d, mode):
        name = _g(d, "name")
        detail = {"mode": mode}
        message = f"add {kind} {name} on {key}"
        if kind == "check":
            expression = _g(d, "expression")
            detail["expression"] = expression
            message = f"{message}: {expression}"
        self._add("add_constraint", uid, key, message, constraint=name,
                  constraint_kind=kind, detail=detail)

    def _widens(self):
        drops = {}
        for ch in self.changes:
            if ch.kind == "drop_constraint" and ch.constraint_kind == "check":
                drops.setdefault(ch.unique_id, []).append(ch)
        for ch in self.changes:
            if not (ch.kind == "add_constraint" and ch.constraint_kind == "check"
                    and ch.detail.get("mode") == "native" and ch.unique_id in drops):
                continue
            new = self._value_list(ch.detail["expression"])
            if new is None:
                continue
            unvalidated = self.unvalidated.get(ch.unique_id, set())
            for dr in drops[ch.unique_id]:
                if str(dr.detail["name"]).lower() in unvalidated:
                    continue
                old = self._value_list(dr.detail["expression"])
                if old is not None and old[0] == new[0] and old[1] <= new[1]:
                    ch.detail["widens"] = dr.detail["name"]
                    break

    # ---- indexes and grants

    def _indexes(self, ent, cnode, key):
        uid = _g(ent, "unique_id")
        cat_idx = {self._nk(_g(i, "name")): i for i in _g(cnode, "indexes") or []}
        des_idx = {self._nk(_g(i, "name")): i for i in _g(ent, "indexes") or []}
        for k, di in des_idx.items():
            ci = cat_idx.get(k)
            if ci is not None and _lc(_g(di, "columns")) == _lc(_g(ci, "columns")):
                continue
            if ci is not None:
                self._drop_index(uid, key, ci)
            name = _g(di, "name")
            self._add("add_index", uid, key, f"add index {name} on {key}",
                      constraint=name, constraint_kind="index")
        for k, ci in cat_idx.items():
            if k not in des_idx:
                self._drop_index(uid, key, ci)

    def _drop_index(self, uid, key, ci):
        cname = _g(ci, "name")
        self._add("drop_index", uid, key, f"drop index {cname} on {key}",
                  constraint=cname, constraint_kind="index", detail={"name": cname})

    def _grant_pairs(self, node):
        pairs = set()
        for g in _g(node, "grants") or []:
            for role in _g(g, "to") or []:
                pairs.add((_g(g, "privilege"), role))
        return pairs

    def _grants(self, ent, key):
        if not _g(self.caps, "grants"):
            return
        uid = _g(ent, "unique_id")
        desired = self._grant_pairs(ent)
        prev = self.prev_nodes.get(uid)
        previous = self._grant_pairs(prev) if prev is not None else set()
        for priv, role in sorted(desired - previous):
            self._add("grant", uid, key, f"grant {priv} on {key} to {role}",
                      detail={"privilege": priv, "role": role})
        for priv, role in sorted(previous - desired):
            self._add("revoke", uid, key, f"revoke {priv} on {key} from {role}",
                      detail={"privilege": priv, "role": role})


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    """Compare `manifest` (desired) with `catalog` (actual) and return a ChangeSet."""
    mt = _load_dep("manifest-types", "manifest_types", repo_root)
    ts = _load_dep("type-system", "type_system", repo_root)
    return _Differ(mt, ts, manifest, catalog, dialect, modes, previous).run()
