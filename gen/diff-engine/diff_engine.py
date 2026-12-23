"""Diff engine: compares a desired manifest with a target catalog and lists
every difference as a classified change."""

import dataclasses
import importlib.util
import sys
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Optional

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
    changes: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# --------------------------------------------------------------------------
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    p = Path(__file__).resolve().parent
    while True:
        if p.name == "gen":
            return p.parent
        if p.parent == p:
            return None
        p = p.parent


def _load(module_name, slug, repo_root):
    base = None
    if repo_root is not None:
        cand = Path(repo_root) / "gen" / slug
        if cand.is_dir():
            base = cand
    if base is None:
        base = _tool_root() / "gen" / slug
    pkg_init = base / module_name / "__init__.py"
    is_pkg = pkg_init.is_file()
    path = pkg_init if is_pkg else base / (module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name,
        str(path),
        submodule_search_locations=[str(path.parent)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _sqlglot_dialect(name):
    try:
        _SqlglotDialect.get_or_raise(name)
    except ValueError:
        return None
    return name


def _strip_parens_fn(node):
    if isinstance(node, exp.Paren):
        return node.this
    return node


def _ident_fn(node):
    if isinstance(node, exp.Identifier):
        return exp.Identifier(this=node.name.lower(), quoted=False)
    return node


@lru_cache(maxsize=None)
def _stripped(text, d):
    tree = sqlglot.parse_one(text, read=d)
    while tree.find(exp.Paren) is not None:
        tree = tree.transform(_strip_parens_fn)
    return tree


@lru_cache(maxsize=None)
def _canon(text, d):
    return _stripped(text, d).transform(_ident_fn)


def _text_norm(text):
    out = []
    in_quote = False
    for ch in text:
        if ch == "'":
            in_quote = not in_quote
        if ch == '"' and not in_quote:
            continue
        out.append(ch)
    s = "".join("".join(out).lower().split())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _equivalent(a, b, d):
    try:
        ta = _canon(a, d)
        tb = _canon(b, d)
    except Exception:
        return _text_norm(a) == _text_norm(b)
    return ta == tb


def _value_list(text, d):
    try:
        tree = _stripped(text, d)
    except Exception:
        return None
    if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column):
        return None
    values = set()
    for v in tree.expressions:
        if isinstance(v, exp.Boolean):
            values.add(("b", bool(v.this)))
        elif isinstance(v, exp.Literal):
            values.add(("s", v.this) if v.is_string else ("n", Decimal(v.this)))
        elif isinstance(v, exp.Neg) and isinstance(v.this, exp.Literal) and not v.this.is_string:
            values.add(("n", -Decimal(v.this.this)))
        else:
            return None
    if not values:
        return None
    return tree.this.name.lower(), values


def _lower_list(cols):
    return [str(c).lower() for c in (cols or [])]


def _phys(node, key):
    return (_g(node, "physical") or {}).get(key) or {}


def _ci(text):
    return None if text is None else str(text).strip().lower()


# --------------------------------------------------------------------------
# main


class _Ctx:
    pass


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    ts = _load("type_system", "type-system", repo_root)
    mt = _load("manifest_types", "manifest-types", repo_root)

    ctx = _Ctx()
    ctx.ts = ts
    ctx.rk = mt.relation_key
    ctx.dialect = dialect
    ctx.caps = _g(dialect, "capabilities")
    ctx.modes = modes or {}
    ctx.maxlen = _g(ctx.caps, "max_identifier_length")
    ctx.sg = _sqlglot_dialect(_g(dialect, "name"))
    dname = _g(dialect, "name")
    ctx.phys_key = _g(dialect, "variant") if dname == "tsql" else dname
    ctx.manifest_nodes = _g(manifest, "nodes") or {}
    ctx.warnings = []

    cat_nodes = [
        n
        for n in (_g(catalog, "nodes") or {}).values()
        if str(_g(n, "name") or "").lower() not in _AUDIT_TABLES
    ]
    by_key = {}
    for n in cat_nodes:
        by_key.setdefault(ctx.rk(n).lower(), n)

    prev_nodes = (_g(previous, "nodes") or {}) if previous is not None else {}

    changes = []
    matched = set()
    for uid, ent in ctx.manifest_nodes.items():
        if _g(ent, "resource_type") != "entity":
            continue
        rk = ctx.rk(ent)
        cat = by_key.get(rk.lower())
        if cat is not None:
            matched.add(rk.lower())
        renamed = _g(ent, "renamed_from")
        if cat is None and renamed:
            old_key = ctx.rk(dataclasses.replace(ent, name=renamed))
            cat = by_key.get(old_key.lower())
            if cat is not None:
                matched.add(old_key.lower())
                changes.append(
                    Change(
                        "rename_table", uid, rk, "safe",
                        detail={"from": renamed, "to": _g(ent, "name")},
                        message=f"rename table {old_key} to {rk}",
                    )
                )
        prev = prev_nodes.get(uid)
        if cat is None:
            changes.append(
                Change("create_table", uid, rk, "additive", detail={},
                       message=f"create table {rk}")
            )
        else:
            changes.extend(_diff_entity(ctx, ent, cat, rk, uid, prev))
        if _g(ctx.caps, "grants"):
            changes.extend(_diff_grants(ent, prev, rk, uid))

    prev_keys = {
        ctx.rk(n).lower()
        for n in prev_nodes.values()
        if _g(n, "resource_type") == "entity"
    }
    unmanaged = []
    for n in cat_nodes:
        key = ctx.rk(n)
        if key.lower() in matched:
            continue
        if key.lower() in prev_keys:
            changes.append(
                Change("drop_table", _g(n, "unique_id"), key, "destructive",
                       detail={}, message=f"drop table {key}")
            )
        else:
            unmanaged.append(key)

    changes.sort(key=_sort_key)
    return ChangeSet(changes=changes, unmanaged=sorted(unmanaged), warnings=ctx.warnings)


def _sort_key(c):
    return (c.relation_key, _KIND_INDEX[c.kind], c.column or c.constraint or "")


def _diff_grants(ent, prev, rk, uid):
    def pairs(node):
        out = set()
        for g in _g(node, "grants") or []:
            for role in _g(g, "to") or []:
                out.add((_g(g, "privilege"), role))
        return out

    desired = pairs(ent)
    before = pairs(prev) if prev is not None else set()
    out = []
    for priv, role in sorted(desired - before):
        out.append(
            Change("grant", uid, rk, "safe", detail={"privilege": priv, "role": role},
                   message=f"grant {priv} on {rk} to {role}")
        )
    for priv, role in sorted(before - desired):
        out.append(
            Change("revoke", uid, rk, "safe", detail={"privilege": priv, "role": role},
                   message=f"revoke {priv} on {rk} from {role}")
        )
    return out


def _diff_entity(ctx, ent, cat, rk, uid, prev):
    out = []
    caps = ctx.caps
    if prev is not None and _phys(prev, ctx.phys_key) != _phys(ent, ctx.phys_key):
        out.append(
            Change("rebuild_table", uid, rk, "destructive",
                   detail={"reason": "physical options changed"},
                   message=f"rebuild table {rk}: physical options changed")
        )
        return out

    out.extend(_diff_columns(ctx, ent, cat, rk, uid))

    if _g(caps, "comments"):
        want = _g(ent, "description") or ""
        have = _g(cat, "description") or ""
        if want != have:
            out.append(
                Change("alter_table_comment", uid, rk, "safe",
                       detail={"from": have, "to": want},
                       message=f"change comment of {rk}")
            )

    out.extend(_diff_constraints(ctx, ent, cat, rk, uid, prev))

    if _g(caps, "indexes"):
        out.extend(_diff_indexes(ctx, ent, cat, rk, uid))
    return out


def _diff_columns(ctx, ent, cat, rk, uid):
    out = []
    caps = ctx.caps
    cat_cols = list(_g(cat, "columns") or [])
    by_name = {}
    for c in cat_cols:
        by_name.setdefault(str(_g(c, "name")).lower(), c)
    used = set()
    pairs = []
    pending = []
    for col in _g(ent, "columns") or []:
        key = str(_g(col, "name")).lower()
        if key in by_name and key not in used:
            used.add(key)
            pairs.append((col, by_name[key]))
        else:
            pending.append(col)
    for col in pending:
        name = _g(col, "name")
        renamed = _g(col, "renamed_from")
        rkey = str(renamed).lower() if renamed else None
        if rkey is not None and rkey in by_name and rkey not in used:
            used.add(rkey)
            out.append(
                Change("rename_column", uid, rk, "safe", column=name,
                       detail={"from": _g(by_name[rkey], "name"), "to": name},
                       message=f"rename column {rk}.{_g(by_name[rkey], 'name')} to {name}")
            )
            pairs.append((col, by_name[rkey]))
        else:
            requires_empty = (not _g(col, "nullable")) and _g(col, "default") is None
            out.append(
                Change("add_column", uid, rk, "additive", column=name,
                       detail={"requires_empty_table": bool(requires_empty)},
                       message=f"add column {rk}.{name}")
            )
            desc = _g(col, "description") or ""
            if _g(caps, "comments") and desc:
                out.append(
                    Change("alter_column_comment", uid, rk, "safe", column=name,
                           detail={"from": "", "to": desc},
                           message=f"change comment of {rk}.{name}")
                )
    for c in cat_cols:
        if str(_g(c, "name")).lower() not in used:
            out.append(
                Change("drop_column", uid, rk, "destructive", column=_g(c, "name"),
                       detail={}, message=f"drop column {rk}.{_g(c, 'name')}")
            )
    for col, cc in pairs:
        out.extend(_compare_column(ctx, col, cc, rk, uid))
    return out


def _compare_column(ctx, col, cc, rk, uid):
    out = []
    d = ctx.dialect
    ts = ctx.ts
    name = _g(col, "name")

    want_phys = d.normalize_physical(d.render_type(_g(col, "type")))
    cat_phys = (_g(cc, "meta") or {}).get("physical_type")
    if cat_phys is None:
        have_phys = d.normalize_physical(d.render_type(_g(cc, "type")))
    else:
        have_phys = d.normalize_physical(cat_phys)
    if want_phys != have_phys:
        new_t = ts.parse_type(_g(col, "type"))
        try:
            old_t = ts.parse_type(_g(cc, "type"))
            kind = ts.classify_change(old_t, new_t)
        except ts.TypeParseError:
            kind = "incompatible"
        if kind != "identical":
            if kind == "widening":
                cls, verb = "safe", "widen"
            elif kind == "narrowing":
                cls, verb = "destructive", "narrow"
            else:
                cls, verb = "destructive", "change type of"
            out.append(
                Change("alter_column_type", uid, rk, cls, column=name,
                       detail={"from_type": have_phys, "to_type": want_phys, "change": kind},
                       message=f"{verb} {rk}.{name} from {have_phys} to {want_phys}")
            )

    want_null = bool(_g(col, "nullable"))
    if want_null != bool(_g(cc, "nullable")):
        out.append(
            Change("alter_column_nullable", uid, rk, "safe", column=name,
                   detail={"nullable": want_null},
                   message=f"make {rk}.{name} {'nullable' if want_null else 'not null'}")
        )

    want_id = bool(_g(col, "identity"))
    have_id = bool(_g(cc, "identity"))
    if want_id != have_id:
        ctx.warnings.append(f"cannot change identity of {rk}.{name}")
    elif not want_id:
        default = _g(col, "default")
        have_def = _g(cc, "default")
        if _g(col, "default_sql"):
            want_def = d.normalize_default(default)
            if want_def is None or have_def is None:
                same = want_def is None and have_def is None
            else:
                same = _equivalent(str(want_def), str(have_def), ctx.sg)
            detail = {"from": have_def, "to": default, "sql": True}
        else:
            want_def = None if default is None else d.normalize_default(d.render_default(default))
            same = _ci(want_def) == _ci(have_def)
            detail = {"from": have_def, "to": default}
        if not same:
            out.append(
                Change("alter_column_default", uid, rk, "safe", column=name, detail=detail,
                       message=f"change default of {rk}.{name} from {have_def} to {default}")
            )

    if _g(ctx.caps, "comments"):
        want = _g(col, "description") or ""
        have = _g(cc, "description") or ""
        if want != have:
            out.append(
                Change("alter_column_comment", uid, rk, "safe", column=name,
                       detail={"from": have, "to": want},
                       message=f"change comment of {rk}.{name}")
            )
    return out


def _name_key(ctx, name):
    return str(name)[: ctx.maxlen].lower()


def _constraints_of(node, checks):
    out = []
    pk = _g(node, "primary_key")
    if pk is not None:
        out.append(("primary_key", pk))
    for u in _g(node, "unique_keys") or []:
        out.append(("unique", u))
    for f in _g(node, "foreign_keys") or []:
        out.append(("foreign_key", f))
    for c in checks:
        out.append(("check", c))
    return out


def _matches(ctx, kind, dk, ck):
    if kind in ("primary_key", "unique"):
        return _lower_list(_g(dk, "columns")) == _lower_list(_g(ck, "columns"))
    if kind == "foreign_key":
        if _lower_list(_g(dk, "columns")) != _lower_list(_g(ck, "columns")):
            return False
        if _lower_list(_g(dk, "referenced_columns")) != _lower_list(_g(ck, "referenced_columns")):
            return False
        ref_node = ctx.manifest_nodes.get(_g(dk, "ref_unique_id"))
        want_ref = ctx.rk(ref_node).lower() if ref_node is not None else None
        have_ref = str(_g(ck, "ref_unique_id")).removeprefix("table.").lower()
        return want_ref == have_ref
    if _g(ctx.caps, "constraint_names"):
        return _name_key(ctx, _g(dk, "name")) == _name_key(ctx, _g(ck, "name"))
    return _equivalent(str(_g(dk, "expression")), str(_g(ck, "expression")), ctx.sg)


def _diff_constraints(ctx, ent, cat, rk, uid, prev):
    caps = ctx.caps
    d = ctx.dialect
    mode_map = ctx.modes.get(uid) or {}

    desired_checks = list(_g(ent, "checks") or []) + list(d.accepted_value_checks(ent) or [])
    desired = [
        (kind, k, mode_map.get(_g(k, "name"), "native"))
        for kind, k in _constraints_of(ent, desired_checks)
    ]
    cat_list = _constraints_of(cat, list(_g(cat, "checks") or []))
    consumed = [False] * len(cat_list)
    redrop = set()

    prev_checks = {}
    if prev is not None:
        for pc in list(_g(prev, "checks") or []) + list(d.accepted_value_checks(prev) or []):
            prev_checks.setdefault(_name_key(ctx, _g(pc, "name")), pc)

    def find(kind, k):
        for i, (ckind, ck) in enumerate(cat_list):
            if not consumed[i] and ckind == kind and _matches(ctx, kind, k, ck):
                return i
        return None

    adds = []
    kept = []
    for kind, k, mode in desired:
        if mode not in ("native", "informational"):
            continue
        i = find(kind, k)
        if i is None:
            adds.append((kind, k, mode))
            continue
        consumed[i] = True
        if kind == "check" and _g(caps, "constraint_names"):
            pc = prev_checks.get(_name_key(ctx, _g(k, "name")))
            if pc is not None and not _equivalent(
                str(_g(pc, "expression")), str(_g(k, "expression")), ctx.sg
            ):
                redrop.add(i)
                adds.append((kind, k, mode))
                continue
        kept.append((kind, k, mode, i))

    if not _g(caps, "drop_constraint"):
        kept_test = []
        for kind, k, mode in desired:
            if mode != "test" or kind == "foreign_key":
                continue
            i = find(kind, k)
            if i is not None:
                consumed[i] = True
                kept_test.append(i)
        for i in sorted(kept_test):
            ckind, ck = cat_list[i]
            ctx.warnings.append(
                f"keeping {ckind} {_g(ck, 'name')} on {rk}: the model sets its enforcement "
                f"to test, but {_g(caps, 'dialect')} can't drop it without rebuilding the "
                f"table, so the database still enforces it"
            )

    unvalidated = {
        str(x).lower() for x in (_g(cat, "meta") or {}).get("unvalidated_constraints", [])
    }

    out = []
    drop_checks = []
    for i, (ckind, ck) in enumerate(cat_list):
        if consumed[i] and i not in redrop:
            continue
        cname = _g(ck, "name")
        detail = {"name": cname}
        if ckind == "check":
            expr = _g(ck, "expression")
            detail["expression"] = expr
            msg = f"drop check {cname} on {rk}: {expr}"
        else:
            msg = f"drop {ckind} {cname} on {rk}"
        ch = Change("drop_constraint", uid, rk, "safe", constraint=cname,
                    constraint_kind=ckind, detail=detail, message=msg)
        out.append(ch)
        if ckind == "check":
            drop_checks.append(ch)

    drop_checks.sort(key=_sort_key)

    for kind, k, mode in adds:
        name = _g(k, "name")
        detail = {"mode": mode}
        if kind == "check":
            expr = _g(k, "expression")
            detail["expression"] = expr
            msg = f"add check {name} on {rk}: {expr}"
            if mode == "native":
                widens = _widens(ctx, expr, drop_checks, unvalidated)
                if widens is not None:
                    detail["widens"] = widens
        else:
            msg = f"add {kind} {name} on {rk}"
        out.append(Change("add_constraint", uid, rk, "additive", constraint=name,
                          constraint_kind=kind, detail=detail, message=msg))

    for kind, k, mode, i in kept:
        if mode != "native" or kind not in ("check", "foreign_key"):
            continue
        cname = _g(cat_list[i][1], "name")
        if str(cname).lower() in unvalidated:
            out.append(
                Change("validate_constraint", uid, rk, "safe", constraint=_g(k, "name"),
                       constraint_kind=kind, detail={"name": cname},
                       message=f"validate {kind} {cname} on {rk}")
            )
    return out


def _widens(ctx, expr, drop_checks, unvalidated):
    new = _value_list(str(expr), ctx.sg)
    if new is None:
        return None
    for ch in drop_checks:
        cname = ch.detail["name"]
        if str(cname).lower() in unvalidated:
            continue
        old = _value_list(str(ch.detail["expression"]), ctx.sg)
        if old is not None and old[0] == new[0] and old[1] <= new[1]:
            return cname
    return None


def _diff_indexes(ctx, ent, cat, rk, uid):
    out = []
    cat_idx = list(_g(cat, "indexes") or [])
    by_name = {}
    for ix in cat_idx:
        by_name.setdefault(_name_key(ctx, _g(ix, "name")), ix)
    seen = set()

    def drop(ix):
        cname = _g(ix, "name")
        return Change("drop_index", uid, rk, "safe", constraint=cname, constraint_kind="index",
                      detail={"name": cname}, message=f"drop index {cname} on {rk}")

    def add(ix):
        name = _g(ix, "name")
        return Change("add_index", uid, rk, "safe", constraint=name, constraint_kind="index",
                      detail={}, message=f"add index {name} on {rk}")

    for ix in _g(ent, "indexes") or []:
        key = _name_key(ctx, _g(ix, "name"))
        c = by_name.get(key)
        if c is None:
            out.append(add(ix))
            continue
        seen.add(key)
        if _lower_list(_g(ix, "columns")) != _lower_list(_g(c, "columns")):
            out.append(drop(c))
            out.append(add(ix))
    for c in cat_idx:
        if _name_key(ctx, _g(c, "name")) not in seen:
            out.append(drop(c))
    return out
