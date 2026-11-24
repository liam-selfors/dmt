"""Diff engine: compares a desired manifest with a catalog and lists classified changes."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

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

_AUDIT_TABLES = {"dmt_audit", "dmt_deploy_lock"}

_TYPE_VERBS = {"widening": "widen", "narrowing": "narrow", "incompatible": "change type of"}


@dataclass
class Change:
    kind: str
    unique_id: str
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


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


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
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _lc(x):
    return (x or "").lower()


def _cols(lst):
    return [str(c).lower() for c in (lst or [])]


def _expr(text):
    s = "".join(str(text or "").lower().split())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _dnorm(x):
    return None if x is None else str(x).strip().lower()


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    mt = _load("manifest-types", "manifest_types", repo_root)
    ts = _load("type-system", "type_system", repo_root)

    def rk_of(n):
        return mt.relation_key(n)

    caps = _get(dialect, "capabilities")
    m_nodes = _get(manifest, "nodes") or {}
    c_nodes = _get(catalog, "nodes") or {}
    p_nodes = _get(previous, "nodes") or {}

    entries = []
    warnings = []

    def emit(kind, uid, rk, message, detail, *, column=None, constraint=None,
             constraint_kind=None, classification=None, rank=None, sub=0):
        ch = Change(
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
        key = (
            rk,
            _RANK[kind] if rank is None else rank,
            column or constraint or "",
            sub,
            repr(sorted(detail.items())),
        )
        entries.append((key, ch))

    def grants(ent, prev, uid, rk):
        if not _get(caps, "grants"):
            return

        def pairs(n):
            return {
                (_get(g, "privilege"), role)
                for g in (_get(n, "grants") or [])
                for role in (_get(g, "to") or [])
            }

        desired = pairs(ent)
        old = pairs(prev)
        for priv, role in sorted(desired - old):
            emit("grant", uid, rk, f"grant {priv} on {rk} to {role}",
                 {"privilege": priv, "role": role})
        for priv, role in sorted(old - desired):
            emit("revoke", uid, rk, f"revoke {priv} on {rk} from {role}",
                 {"privilege": priv, "role": role})

    entities = sorted(
        [n for n in m_nodes.values() if _get(n, "resource_type") == "entity"],
        key=lambda n: (rk_of(n).lower(), _get(n, "unique_id")),
    )
    prev_entities = {
        _get(n, "unique_id"): n
        for n in p_nodes.values()
        if _get(n, "resource_type") == "entity"
    }
    catalog_by_rk = {}
    for n in c_nodes.values():
        if _lc(_get(n, "name")) in _AUDIT_TABLES:
            continue
        catalog_by_rk[rk_of(n).lower()] = n
    matched = set()

    for ent in entities:
        uid = _get(ent, "unique_id")
        rk = rk_of(ent)
        key = rk.lower()
        prev = prev_entities.get(uid)
        node = catalog_by_rk.get(key)
        if node is not None:
            matched.add(key)
        else:
            rf = _get(ent, "renamed_from")
            if rf:
                old_key = key.rsplit(".", 1)[0] + "." + rf.lower()
                node = catalog_by_rk.get(old_key)
                if node is not None:
                    matched.add(old_key)
                    emit("rename_table", uid, rk,
                         f"rename table {rk_of(node)} to {rk}",
                         {"from": rf, "to": _get(ent, "name")})
        if node is None:
            emit("create_table", uid, rk, f"create table {rk}", {})
            grants(ent, None, uid, rk)
            continue

        if prev is not None:
            if _get(dialect, "name") == "tsql":
                pkey = _get(dialect, "variant")
            else:
                pkey = _get(dialect, "name")
            old_phys = _get(_get(prev, "physical") or {}, pkey) or {}
            new_phys = _get(_get(ent, "physical") or {}, pkey) or {}
            if old_phys != new_phys:
                emit("rebuild_table", uid, rk,
                     f"rebuild table {rk}: physical options changed",
                     {"reason": "physical options changed"})
                grants(ent, prev, uid, rk)
                continue

        # Columns
        cat_cols = {}
        for c in _get(node, "columns") or []:
            cat_cols.setdefault(_lc(_get(c, "name")), c)
        used = set()
        pairs = []
        unmatched = []
        for dc in _get(ent, "columns") or []:
            k = _lc(_get(dc, "name"))
            if k in cat_cols:
                used.add(k)
                pairs.append((dc, cat_cols[k]))
            else:
                unmatched.append(dc)
        still = []
        for dc in unmatched:
            k = _lc(_get(dc, "renamed_from"))
            if k in cat_cols and k not in used:
                used.add(k)
                cc = cat_cols[k]
                name = _get(dc, "name")
                emit("rename_column", uid, rk,
                     f"rename column {rk}.{_get(cc, 'name')} to {name}",
                     {"from": _get(cc, "name"), "to": name}, column=name)
                pairs.append((dc, cc))
            else:
                still.append(dc)

        for dc, cc in pairs:
            col = _get(dc, "name")
            to_t = dialect.normalize_physical(dialect.render_type(_get(dc, "type")))
            phys = _get(_get(cc, "meta") or {}, "physical_type")
            from_t = dialect.normalize_physical(
                phys if phys else dialect.render_type(_get(cc, "type"))
            )
            if from_t != to_t:
                try:
                    change = ts.classify_change(
                        ts.parse_type(_get(cc, "type")), ts.parse_type(_get(dc, "type"))
                    )
                except ts.TypeParseError:
                    change = "incompatible"
                if change != "identical":
                    emit("alter_column_type", uid, rk,
                         f"{_TYPE_VERBS[change]} {rk}.{col} from {from_t} to {to_t}",
                         {"from_type": from_t, "to_type": to_t, "change": change},
                         column=col,
                         classification="safe" if change == "widening" else "destructive")

            nullable = bool(_get(dc, "nullable"))
            if nullable != bool(_get(cc, "nullable")):
                emit("alter_column_nullable", uid, rk,
                     f"set {rk}.{col} {'nullable' if nullable else 'NOT NULL'}",
                     {"nullable": nullable}, column=col)

            if not _get(dc, "identity") and not _get(cc, "identity"):
                dd = _get(dc, "default")
                to_d = None if dd is None else dialect.normalize_default(
                    dialect.render_default(str(dd)))
                from_d = _get(cc, "default")
                if _dnorm(to_d) != _dnorm(from_d):
                    emit("alter_column_default", uid, rk,
                         f"change default of {rk}.{col} from {from_d} to {to_d}",
                         {"from": from_d, "to": to_d}, column=col)

            if _get(caps, "comments"):
                to_c = _get(dc, "description") or ""
                from_c = _get(cc, "description") or ""
                if to_c != from_c:
                    emit("alter_column_comment", uid, rk,
                         f"change comment of {rk}.{col}",
                         {"from": from_c, "to": to_c}, column=col)

            if bool(_get(dc, "identity")) != bool(_get(cc, "identity")):
                warnings.append(f"cannot change identity of {rk}.{col}")

        for dc in still:
            col = _get(dc, "name")
            req = (not _get(dc, "nullable")) and _get(dc, "default") is None
            emit("add_column", uid, rk, f"add column {rk}.{col}",
                 {"requires_empty_table": req}, column=col)
        for k, cc in cat_cols.items():
            if k not in used:
                col = _get(cc, "name")
                emit("drop_column", uid, rk, f"drop column {rk}.{col}", {}, column=col)

        if _get(caps, "comments"):
            to_c = _get(ent, "description") or ""
            from_c = _get(node, "description") or ""
            if to_c != from_c:
                emit("alter_table_comment", uid, rk, f"change comment of table {rk}",
                     {"from": from_c, "to": to_c})

        # Constraints
        emodes = _get(modes, uid) or {}

        def add_constraint(kind, d, rank=None, sub=0):
            name = _get(d, "name")
            mode = _get(emodes, name)
            emit("add_constraint", uid, rk,
                 f"add {kind.replace('_', ' ')} constraint {name} on {rk}",
                 {"mode": mode}, constraint=name, constraint_kind=kind,
                 rank=rank, sub=sub)

        def drop_constraint(kind, c, rank=None, sub=0):
            name = _get(c, "name")
            emit("drop_constraint", uid, rk,
                 f"drop {kind.replace('_', ' ')} constraint {name} on {rk}",
                 {"name": name}, constraint=name, constraint_kind=kind,
                 rank=rank, sub=sub)

        def match_list(kind, desired, existing, eq, on_match=lambda d, c: None):
            remaining = list(existing)
            for d in desired:
                if _get(emodes, _get(d, "name")) not in ("native", "informational"):
                    continue
                for i, c in enumerate(remaining):
                    if eq(d, c):
                        del remaining[i]
                        on_match(d, c)
                        break
                else:
                    add_constraint(kind, d)
            for c in remaining:
                drop_constraint(kind, c)

        def key_eq(d, c):
            return _cols(_get(d, "columns")) == _cols(_get(c, "columns"))

        match_list("primary_key",
                   [x for x in [_get(ent, "primary_key")] if x is not None],
                   [x for x in [_get(node, "primary_key")] if x is not None],
                   key_eq)
        match_list("unique", _get(ent, "unique_keys") or [],
                   _get(node, "unique_keys") or [], key_eq)

        def fk_eq(d, c):
            d_ref = rk_of(m_nodes[_get(d, "ref_unique_id")]).lower()
            c_ref = str(_get(c, "ref_unique_id")).split(".", 1)[-1].lower()
            return (
                _cols(_get(d, "columns")) == _cols(_get(c, "columns"))
                and _cols(_get(d, "referenced_columns")) == _cols(_get(c, "referenced_columns"))
                and d_ref == c_ref
            )

        match_list("foreign_key", _get(ent, "foreign_keys") or [],
                   _get(node, "foreign_keys") or [], fk_eq)

        if _get(caps, "constraint_names"):
            prev_checks = {_lc(_get(pc, "name")): pc for pc in (_get(prev, "checks") or [])}

            def check_eq(d, c):
                return _lc(_get(d, "name")) == _lc(_get(c, "name"))

            def check_replaced(d, c):
                pc = prev_checks.get(_lc(_get(d, "name")))
                if pc is not None and _expr(_get(pc, "expression")) != _expr(_get(d, "expression")):
                    rank = _RANK["add_constraint"]
                    drop_constraint("check", c, rank=rank, sub=0)
                    add_constraint("check", d, rank=rank, sub=1)

            match_list("check", _get(ent, "checks") or [], _get(node, "checks") or [],
                       check_eq, check_replaced)
        else:
            def check_expr_eq(d, c):
                return _expr(_get(d, "expression")) == _expr(_get(c, "expression"))

            match_list("check", _get(ent, "checks") or [], _get(node, "checks") or [],
                       check_expr_eq)

        # Indexes
        if _get(caps, "indexes"):
            cat_ix = {_lc(_get(i, "name")): i for i in (_get(node, "indexes") or [])}
            des_ix = {_lc(_get(i, "name")): i for i in (_get(ent, "indexes") or [])}

            def add_index(i):
                name = _get(i, "name")
                emit("add_index", uid, rk, f"add index {name} on {rk}", {},
                     constraint=name, constraint_kind="index")

            def drop_index(i):
                name = _get(i, "name")
                emit("drop_index", uid, rk, f"drop index {name} on {rk}", {"name": name},
                     constraint=name, constraint_kind="index")

            for k, d in des_ix.items():
                c = cat_ix.get(k)
                if c is None:
                    add_index(d)
                elif _cols(_get(d, "columns")) != _cols(_get(c, "columns")):
                    drop_index(c)
                    add_index(d)
            for k, c in cat_ix.items():
                if k not in des_ix:
                    drop_index(c)

        grants(ent, prev, uid, rk)

    prev_rks = {rk_of(n).lower() for n in prev_entities.values()}
    unmanaged = []
    for key, n in catalog_by_rk.items():
        if key in matched:
            continue
        crk = rk_of(n)
        if key in prev_rks:
            emit("drop_table", _get(n, "unique_id"), crk, f"drop table {crk}", {})
        else:
            unmanaged.append(crk)
    unmanaged.sort()

    entries.sort(key=lambda e: e[0])
    return ChangeSet(changes=[e[1] for e in entries], unmanaged=unmanaged, warnings=warnings)
