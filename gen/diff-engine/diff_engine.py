"""Diff engine: compares a desired manifest with a target's catalog."""
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect


_KIND_ORDER = {
    "create_table": 0,
    "drop_table": 1,
    "rename_table": 2,
    "rebuild_table": 3,
    "add_column": 4,
    "drop_column": 5,
    "rename_column": 6,
    "alter_column_type": 7,
    "alter_column_nullable": 8,
    "alter_column_default": 9,
    "alter_table_comment": 10,
    "alter_column_comment": 10,
    "add_constraint": 11,
    "drop_constraint": 12,
    "add_index": 13,
    "drop_index": 13,
    "grant": 14,
    "revoke": 14,
}

_AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}


@dataclass
class Change:
    kind: str = None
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
# dependency loading

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load(repo_root, slug, mod_name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, mod_name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, mod_name, "__init__.py")
    existing = sys.modules.get(mod_name)
    if existing is not None and os.path.realpath(
            getattr(existing, "__file__", None) or "") == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# --------------------------------------------------------------------------
# check expression equivalence

def _sg_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _canon(tree):
    while isinstance(tree, exp.Paren):
        tree = tree.this
    for p in list(tree.find_all(exp.Paren)):
        p.replace(p.this)
    return tree.transform(
        lambda n: exp.Identifier(this=n.name.lower(), quoted=False)
        if isinstance(n, exp.Identifier) else n)


def _text_norm(text):
    out = []
    in_str = False
    for ch in text:
        if ch == "'":
            in_str = not in_str
        if ch == '"' and not in_str:
            continue
        out.append(ch)
    t = re.sub(r"\s+", "", "".join(out).lower())
    if t.startswith("(") and t.endswith(")"):
        t = t[1:-1]
    return t


def _equivalent(a, b, read):
    try:
        ta = _canon(sqlglot.parse_one(a, read=read))
        tb = _canon(sqlglot.parse_one(b, read=read))
    except Exception:
        return _text_norm(a) == _text_norm(b)
    return ta == tb


# --------------------------------------------------------------------------
# helpers

def _lower_list(values):
    return [str(v).lower() for v in (values or [])]


def _norm_default(v):
    return None if v is None else str(v).strip().lower()


def _constraints(node, extra_checks):
    out = []
    pk = _g(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    for u in _g(node, "unique_keys") or []:
        out.append(("unique", u))
    for f in _g(node, "foreign_keys") or []:
        out.append(("foreign_key", f))
    for c in list(_g(node, "checks") or []) + list(extra_checks):
        out.append(("check", c))
    return out


# --------------------------------------------------------------------------
# diff

def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    ts = _load(repo_root, "type-system", "type_system")
    rkey = mt.relation_key

    caps = dialect.capabilities
    read = _sg_dialect(dialect.name)
    phys_key = dialect.variant if dialect.name == "tsql" else dialect.name

    nodes = _g(manifest, "nodes")
    entities = sorted(
        ((rkey(n), n) for n in nodes.values()
         if _g(n, "resource_type") == "entity"),
        key=lambda t: t[0])

    cat_by_key = {}
    for n in (_g(catalog, "nodes") or {}).values():
        if str(_g(n, "name")).lower() in _AUDIT_TABLES:
            continue
        cat_by_key[rkey(n).lower()] = n

    prev_by_uid = {}
    prev_keys = set()
    for n in (_g(previous, "nodes") or {}).values():
        if _g(n, "resource_type") == "entity":
            prev_by_uid[_g(n, "unique_id")] = n
            prev_keys.add(rkey(n).lower())

    out = []  # (rank, Change)
    warnings = []
    matched = set()

    def emit(kind, uid, rk, cls, message, column=None, constraint=None,
             constraint_kind=None, detail=None, rank=None):
        out.append(((_KIND_ORDER[kind] if rank is None else rank), Change(
            kind=kind, unique_id=uid, relation_key=rk, classification=cls,
            column=column, constraint=constraint,
            constraint_kind=constraint_kind, detail=detail or {},
            message=message)))

    for rk, e in entities:
        uid = _g(e, "unique_id")
        prev = prev_by_uid.get(uid)
        cat_key = rk.lower()
        cat = cat_by_key.get(cat_key)
        renamed = _g(e, "renamed_from")
        if cat is None and renamed:
            old_rk = rk.rsplit(".", 1)[0] + "." + renamed
            cat_key = old_rk.lower()
            cat = cat_by_key.get(cat_key)
            if cat is not None:
                emit("rename_table", uid, rk, "safe",
                     f"rename table {old_rk} to {rk}",
                     detail={"from": _g(cat, "name"), "to": _g(e, "name")})
        if cat is None:
            emit("create_table", uid, rk, "additive", f"create table {rk}")
        else:
            matched.add(cat_key)
            if prev is not None and \
                    (_g(prev, "physical") or {}).get(phys_key) != \
                    (_g(e, "physical") or {}).get(phys_key):
                emit("rebuild_table", uid, rk, "destructive",
                     f"rebuild table {rk}: physical options changed",
                     detail={"reason": "physical options changed"})
            else:
                _compare_table(e, cat, prev, rk, uid, nodes, dialect, caps,
                               read, modes.get(uid, {}), ts, rkey, emit,
                               warnings)

        if _g(caps, "grants"):
            _compare_grants(e, prev, rk, uid, emit)

    unmanaged = []
    for key, n in cat_by_key.items():
        if key in matched:
            continue
        nrk = rkey(n)
        if key in prev_keys:
            emit("drop_table", _g(n, "unique_id"), nrk, "destructive",
                 f"drop table {nrk}")
        else:
            unmanaged.append(nrk)

    out.sort(key=lambda t: (t[1].relation_key, t[0],
                            (t[1].column or t[1].constraint or "").lower()))
    return ChangeSet(changes=[c for _, c in out], unmanaged=sorted(unmanaged),
                     warnings=warnings)


def _compare_grants(e, prev, rk, uid, emit):
    desired = {(_g(g, "privilege"), r)
               for g in (_g(e, "grants") or []) for r in (_g(g, "to") or [])}
    before = {(_g(g, "privilege"), r)
              for g in (_g(prev, "grants") or []) for r in (_g(g, "to") or [])}
    for priv, role in sorted(desired - before):
        emit("grant", uid, rk, "safe", f"grant {priv} on {rk} to {role}",
             detail={"privilege": priv, "role": role})
    for priv, role in sorted(before - desired):
        emit("revoke", uid, rk, "safe", f"revoke {priv} on {rk} from {role}",
             detail={"privilege": priv, "role": role})


def _compare_table(e, cat, prev, rk, uid, nodes, dialect, caps, read, emodes,
                   ts, rkey, emit, warnings):
    comments = _g(caps, "comments")

    # ---- table comment
    if comments and (_g(e, "description") or "") != (_g(cat, "description") or ""):
        emit("alter_table_comment", uid, rk, "safe",
             f"change comment of table {rk}",
             detail={"from": _g(cat, "description") or "",
                     "to": _g(e, "description") or ""})

    # ---- columns
    cat_cols = {str(_g(c, "name")).lower(): c for c in (_g(cat, "columns") or [])}
    used_cols = set()
    pairs = []
    pending = []
    for dc in _g(e, "columns") or []:
        key = str(_g(dc, "name")).lower()
        if key in cat_cols:
            used_cols.add(key)
            pairs.append((dc, cat_cols[key]))
        else:
            pending.append(dc)
    for dc in pending:
        name = _g(dc, "name")
        rf = _g(dc, "renamed_from")
        rkey_col = str(rf).lower() if rf else None
        if rkey_col is not None and rkey_col in cat_cols and rkey_col not in used_cols:
            used_cols.add(rkey_col)
            cc = cat_cols[rkey_col]
            emit("rename_column", uid, rk, "safe",
                 f"rename column {rk}.{_g(cc, 'name')} to {name}",
                 column=name, detail={"from": _g(cc, "name"), "to": name})
            pairs.append((dc, cc))
        else:
            emit("add_column", uid, rk, "additive", f"add column {rk}.{name}",
                 column=name,
                 detail={"requires_empty_table":
                         (not _g(dc, "nullable")) and _g(dc, "default") is None})
    for key, cc in cat_cols.items():
        if key not in used_cols:
            emit("drop_column", uid, rk, "destructive",
                 f"drop column {rk}.{_g(cc, 'name')}", column=_g(cc, "name"))

    for dc, cc in pairs:
        _compare_column(dc, cc, rk, uid, dialect, comments, ts, emit, warnings)

    # ---- constraints
    names = _g(caps, "constraint_names")
    drop_ok = _g(caps, "drop_constraint")
    desired = _constraints(e, dialect.accepted_value_checks(e))
    existing = _constraints(cat, [])
    used = [False] * len(existing)

    prev_checks = {}
    if prev is not None:
        for c in list(_g(prev, "checks") or []) + list(dialect.accepted_value_checks(prev)):
            prev_checks[str(_g(c, "name")).lower()] = _g(c, "expression")

    def matches(kind, d, c):
        if kind == "check":
            if names:
                return str(_g(d, "name")).lower() == str(_g(c, "name")).lower()
            return _equivalent(_g(d, "expression"), _g(c, "expression"), read)
        if _lower_list(_g(d, "columns")) != _lower_list(_g(c, "columns")):
            return False
        if kind == "foreign_key":
            d_ref = rkey(nodes[_g(d, "ref_unique_id")]).lower()
            c_ref = str(_g(c, "ref_unique_id")).split(".", 1)[1].lower()
            return d_ref == c_ref and \
                _lower_list(_g(d, "referenced_columns")) == \
                _lower_list(_g(c, "referenced_columns"))
        return True

    for kind, d in desired:
        dname = _g(d, "name")
        mode = emodes.get(dname)
        declared = mode in ("native", "informational")
        if not (declared or (mode == "test" and not drop_ok)):
            continue
        hit = None
        for i, (ckind, c) in enumerate(existing):
            if not used[i] and ckind == kind and matches(kind, d, c):
                hit = i
                break
        if hit is not None:
            used[hit] = True
            if declared and kind == "check" and names:
                old = prev_checks.get(str(dname).lower())
                if old is not None and not _equivalent(old, _g(d, "expression"), read):
                    cname = _g(existing[hit][1], "name")
                    rank = _KIND_ORDER["add_constraint"]
                    emit("drop_constraint", uid, rk, "safe",
                         f"drop check {cname} on {rk}", constraint=dname,
                         constraint_kind=kind, detail={"name": cname}, rank=rank)
                    emit("add_constraint", uid, rk, "additive",
                         f"add check {dname} on {rk}", constraint=dname,
                         constraint_kind=kind, detail={"mode": mode})
        elif declared:
            emit("add_constraint", uid, rk, "additive",
                 f"add {kind} {dname} on {rk}", constraint=dname,
                 constraint_kind=kind, detail={"mode": mode})

    for i, (kind, c) in enumerate(existing):
        if not used[i]:
            cname = _g(c, "name")
            emit("drop_constraint", uid, rk, "safe",
                 f"drop {kind} {cname} on {rk}", constraint=cname,
                 constraint_kind=kind, detail={"name": cname})

    # ---- indexes
    if _g(caps, "indexes"):
        d_idx = {str(_g(i, "name")).lower(): i for i in (_g(e, "indexes") or [])}
        c_idx = {str(_g(i, "name")).lower(): i for i in (_g(cat, "indexes") or [])}
        for key, di in d_idx.items():
            dname = _g(di, "name")
            ci = c_idx.get(key)
            if ci is not None and \
                    _lower_list(_g(di, "columns")) != _lower_list(_g(ci, "columns")):
                cname = _g(ci, "name")
                emit("drop_index", uid, rk, "safe",
                     f"drop index {cname} on {rk}", constraint=cname,
                     constraint_kind="index", detail={"name": cname})
                ci = None
            if ci is None:
                emit("add_index", uid, rk, "safe", f"add index {dname} on {rk}",
                     constraint=dname, constraint_kind="index")
        for key, ci in c_idx.items():
            if key not in d_idx:
                cname = _g(ci, "name")
                emit("drop_index", uid, rk, "safe",
                     f"drop index {cname} on {rk}", constraint=cname,
                     constraint_kind="index", detail={"name": cname})


def _compare_column(dc, cc, rk, uid, dialect, comments, ts, emit, warnings):
    name = _g(dc, "name")

    # ---- type
    to_type = dialect.normalize_physical(dialect.render_type(_g(dc, "type")))
    physical = (_g(cc, "meta") or {}).get("physical_type")
    if physical is None:
        from_type = dialect.normalize_physical(dialect.render_type(_g(cc, "type")))
    else:
        from_type = dialect.normalize_physical(physical)
    if from_type != to_type:
        new = ts.parse_type(_g(dc, "type"))
        try:
            change = ts.classify_change(ts.parse_type(_g(cc, "type")), new)
        except ts.TypeParseError:
            change = "incompatible"
        if change != "identical":
            verb = {"widening": "widen", "narrowing": "narrow"}.get(change, "change type of")
            emit("alter_column_type", uid, rk,
                 {"widening": "safe"}.get(change, "destructive"),
                 f"{verb} {rk}.{name} from {from_type} to {to_type}",
                 column=name,
                 detail={"from_type": from_type, "to_type": to_type,
                         "change": change})

    # ---- nullability
    nullable = bool(_g(dc, "nullable"))
    if nullable != bool(_g(cc, "nullable")):
        emit("alter_column_nullable", uid, rk, "safe",
             f"change nullability of {rk}.{name} to {nullable}",
             column=name, detail={"nullable": nullable})

    # ---- default
    if not (_g(dc, "identity") or _g(cc, "identity")):
        raw = _g(dc, "default")
        desired = None if raw is None else \
            dialect.normalize_default(dialect.render_default(raw))
        current = _g(cc, "default")
        if _norm_default(desired) != _norm_default(current):
            emit("alter_column_default", uid, rk, "safe",
                 f"change default of {rk}.{name} from {current} to {desired}",
                 column=name, detail={"from": current, "to": desired})

    # ---- comment
    if comments and (_g(dc, "description") or "") != (_g(cc, "description") or ""):
        emit("alter_column_comment", uid, rk, "safe",
             f"change comment of {rk}.{name}", column=name,
             detail={"from": _g(cc, "description") or "",
                     "to": _g(dc, "description") or ""})

    # ---- identity
    if bool(_g(dc, "identity")) != bool(_g(cc, "identity")):
        warnings.append(f"cannot change identity of {rk}.{name}")
