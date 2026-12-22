"""Diff engine: compare a desired manifest with a target's catalog and list
every difference as a classified change."""

import copy
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from typing import Optional

import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect

KIND_ORDER = (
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
_KIND_RANK = {kind: i for i, kind in enumerate(KIND_ORDER)}

_CLASSIFICATION = {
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

_TYPE_VERBS = {"widening": "widen", "narrowing": "narrow"}
_AUDIT_TABLES = frozenset({"dmt_audit", "dmt_deploy_lock"})
_DECLARED = ("native", "informational")
_PHYSICAL_REASON = "physical options changed"

_DEPENDENCIES = {"manifest_types": "manifest-types", "type_system": "type-system"}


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
# Dependency loading
# --------------------------------------------------------------------------


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return os.path.dirname(path)


def _load(module_name, repo_root):
    rel = os.path.join("gen", _DEPENDENCIES[module_name])
    base = os.path.join(repo_root, rel) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), rel)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _lower(names):
    return [str(n).lower() for n in names]


def _with_name(node, name):
    if isinstance(node, dict):
        return {**node, "name": name}
    clone = copy.copy(node)
    clone.name = name
    return clone


def _sqlglot_dialect(name):
    try:
        Dialect.get_or_raise(name)
    except Exception:
        return None
    return name


def _unparen(tree):
    while tree.find(exp.Paren) is not None:
        tree = tree.transform(lambda n: n.this if isinstance(n, exp.Paren) else n)
    return tree


def _canonical(tree):
    tree = _unparen(tree)
    return tree.transform(
        lambda n: exp.Identifier(this=n.name.lower(), quoted=False)
        if isinstance(n, exp.Identifier)
        else n
    )


def _text_norm(text):
    out = []
    quoted = False
    for ch in text:
        if ch == "'":
            quoted = not quoted
        if ch != '"' or quoted:
            out.append(ch)
    s = "".join("".join(out).lower().split())
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1]
    return s


def _literal(e):
    if isinstance(e, exp.Literal):
        return ("s" if e.is_string else "n", e.this)
    if isinstance(e, exp.Neg) and isinstance(e.this, exp.Literal) and not e.this.is_string:
        return ("n", "-" + e.this.this)
    if isinstance(e, exp.Boolean):
        return ("b", e.this)
    return None


def _default_norm(value):
    return None if value is None else str(value).strip().lower()


# --------------------------------------------------------------------------
# Differ
# --------------------------------------------------------------------------


class _Differ:
    def __init__(self, manifest, catalog, dialect, modes, previous, mt, ts):
        self.mt = mt
        self.ts = ts
        self.dialect = dialect
        self.caps = _get(dialect, "capabilities")
        self.modes = modes
        self.nodes = _get(manifest, "nodes")
        self.catalog_nodes = _get(catalog, "nodes")
        self.previous_nodes = _get(previous, "nodes") or {}
        self.max_length = _get(self.caps, "max_identifier_length")
        name = _get(dialect, "name")
        self.physical_key = _get(dialect, "variant") if name == "tsql" else name
        self.sql_dialect = _sqlglot_dialect(name)
        self.changes = []
        self.warnings = []

    # -- infrastructure ----------------------------------------------------

    def add(self, kind, node, rk, message, detail, *, column=None, constraint=None,
            constraint_kind=None, classification=None):
        self.changes.append(
            Change(
                kind=kind,
                unique_id=_get(node, "unique_id"),
                relation_key=rk,
                classification=classification or _CLASSIFICATION[kind],
                column=column,
                constraint=constraint,
                constraint_kind=constraint_kind,
                detail=detail,
                message=message,
            )
        )

    def name_key(self, name):
        return str(name)[: self.max_length].lower()

    def equivalent(self, a, b):
        try:
            ta = _canonical(sqlglot.parse_one(a, read=self.sql_dialect))
            tb = _canonical(sqlglot.parse_one(b, read=self.sql_dialect))
        except Exception:
            return _text_norm(a) == _text_norm(b)
        return ta == tb

    def in_list(self, text):
        try:
            tree = _unparen(sqlglot.parse_one(text, read=self.sql_dialect))
        except Exception:
            return None
        if not isinstance(tree, exp.In) or not isinstance(tree.this, exp.Column):
            return None
        values = [_literal(e) for e in tree.expressions]
        if not values or None in values:
            return None
        return (tree.this.name.lower(), frozenset(values))

    def physical(self, node):
        return (_get(node, "physical") or {}).get(self.physical_key) or {}

    # -- top level ---------------------------------------------------------

    def run(self):
        rk_of = self.mt.relation_key
        by_rk = {}
        for cnode in self.catalog_nodes.values():
            if str(_get(cnode, "name")).lower() not in _AUDIT_TABLES:
                by_rk[rk_of(cnode)] = cnode
        matched = set()
        for uid, node in self.nodes.items():
            if _get(node, "resource_type") != "entity":
                continue
            matched.add(self.entity(uid, node, by_rk))
        managed = {
            rk_of(n)
            for n in self.previous_nodes.values()
            if _get(n, "resource_type") == "entity"
        }
        unmanaged = []
        for rk in sorted(by_rk):
            if rk in matched:
                continue
            if rk in managed:
                self.add("drop_table", by_rk[rk], rk, f"drop table {rk}", {})
            else:
                unmanaged.append(rk)
        self.changes.sort(
            key=lambda c: (c.relation_key, _KIND_RANK[c.kind], c.column or c.constraint or "")
        )
        return ChangeSet(changes=self.changes, unmanaged=unmanaged, warnings=self.warnings)

    def entity(self, uid, node, by_rk):
        rk = self.mt.relation_key(node)
        renamed_from = _get(node, "renamed_from")
        key = rk
        cnode = by_rk.get(rk)
        if cnode is None and renamed_from:
            key = self.mt.relation_key(_with_name(node, renamed_from))
            cnode = by_rk.get(key)
        previous = self.previous_nodes.get(uid)
        if cnode is None:
            self.add("create_table", node, rk, f"create table {rk}", {})
            self.grants(node, rk, previous)
            return None
        if key != rk:
            self.add(
                "rename_table", node, rk, f"rename table {key} to {rk}",
                {"from": renamed_from, "to": _get(node, "name")},
            )
        self.grants(node, rk, previous)
        if previous is not None and self.physical(node) != self.physical(previous):
            self.add(
                "rebuild_table", node, rk, f"rebuild table {rk}: {_PHYSICAL_REASON}",
                {"reason": _PHYSICAL_REASON},
            )
            return key
        self.columns(node, cnode, rk)
        self.table_comment(node, cnode, rk)
        self.constraints(node, cnode, rk, previous)
        if _get(self.caps, "indexes"):
            self.indexes(node, cnode, rk)
        return key

    # -- columns -----------------------------------------------------------

    def columns(self, node, cnode, rk):
        remaining = {str(_get(c, "name")).lower(): c for c in _get(cnode, "columns")}
        pairs = []
        unmatched = []
        for col in _get(node, "columns"):
            cat = remaining.pop(str(_get(col, "name")).lower(), None)
            if cat is None:
                unmatched.append(col)
            else:
                pairs.append((col, cat))
        for col in unmatched:
            name = _get(col, "name")
            renamed_from = _get(col, "renamed_from")
            cat = remaining.pop(renamed_from.lower(), None) if renamed_from else None
            if cat is None:
                self.add_column(node, rk, col)
                continue
            old = _get(cat, "name")
            self.add(
                "rename_column", node, rk, f"rename column {rk}.{old} to {name}",
                {"from": old, "to": name}, column=name,
            )
            pairs.append((col, cat))
        for cat in remaining.values():
            name = _get(cat, "name")
            self.add("drop_column", node, rk, f"drop column {rk}.{name}", {}, column=name)
        for col, cat in pairs:
            self.compare_column(node, rk, col, cat)

    def add_column(self, node, rk, col):
        name = _get(col, "name")
        requires_empty = not _get(col, "nullable") and _get(col, "default") is None
        self.add(
            "add_column", node, rk, f"add column {rk}.{name}",
            {"requires_empty_table": requires_empty}, column=name,
        )
        description = _get(col, "description")
        if _get(self.caps, "comments") and description:
            self.add(
                "alter_column_comment", node, rk, f"change comment on {rk}.{name}",
                {"from": "", "to": description}, column=name,
            )

    def compare_column(self, node, rk, col, cat):
        d = self.dialect
        name = _get(col, "name")
        desired_type = d.normalize_physical(d.render_type(_get(col, "type")))
        physical = (_get(cat, "meta") or {}).get("physical_type")
        catalog_type = d.normalize_physical(
            physical if physical is not None else d.render_type(_get(cat, "type"))
        )
        if desired_type != catalog_type:
            try:
                change = self.ts.classify_change(
                    self.ts.parse_type(_get(cat, "type")), self.ts.parse_type(_get(col, "type"))
                )
            except ValueError:
                change = "incompatible"
            if change != "identical":
                verb = _TYPE_VERBS.get(change, "change type of")
                self.add(
                    "alter_column_type", node, rk,
                    f"{verb} {rk}.{name} from {catalog_type} to {desired_type}",
                    {"from_type": catalog_type, "to_type": desired_type, "change": change},
                    column=name,
                    classification="safe" if change == "widening" else "destructive",
                )
        identity = bool(_get(col, "identity"))
        catalog_identity = bool(_get(cat, "identity"))
        if identity != catalog_identity:
            self.warnings.append(f"cannot change identity of {rk}.{name}")
        nullable = bool(_get(col, "nullable"))
        if nullable != bool(_get(cat, "nullable")):
            state = "nullable" if nullable else "not null"
            self.add(
                "alter_column_nullable", node, rk, f"make {rk}.{name} {state}",
                {"nullable": nullable}, column=name,
            )
        if not identity and not catalog_identity:
            default = _get(col, "default")
            desired_default = d.normalize_default(
                None if default is None else d.render_default(str(default))
            )
            catalog_default = _get(cat, "default")
            if _default_norm(desired_default) != _default_norm(catalog_default):
                self.add(
                    "alter_column_default", node, rk,
                    f"change default of {rk}.{name} from {catalog_default} to {desired_default}",
                    {"from": catalog_default, "to": desired_default}, column=name,
                )
        if _get(self.caps, "comments"):
            desired = _get(col, "description") or ""
            current = _get(cat, "description") or ""
            if desired != current:
                self.add(
                    "alter_column_comment", node, rk, f"change comment on {rk}.{name}",
                    {"from": current, "to": desired}, column=name,
                )

    def table_comment(self, node, cnode, rk):
        if not _get(self.caps, "comments"):
            return
        desired = _get(node, "description") or ""
        current = _get(cnode, "description") or ""
        if desired != current:
            self.add(
                "alter_table_comment", node, rk, f"change comment on table {rk}",
                {"from": current, "to": desired},
            )

    # -- constraints -------------------------------------------------------

    @staticmethod
    def declared(node):
        items = []
        pk = _get(node, "primary_key")
        if pk is not None:
            items.append(("primary_key", pk))
        items += [("unique", k) for k in _get(node, "unique_keys")]
        items += [("foreign_key", k) for k in _get(node, "foreign_keys")]
        items += [("check", k) for k in _get(node, "checks")]
        return items

    def same(self, kind, desired, current, previous_checks):
        if kind == "check":
            return self.same_check(desired, current, previous_checks)
        if _lower(_get(desired, "columns")) != _lower(_get(current, "columns")):
            return False
        if kind != "foreign_key":
            return True
        desired_ref = self.mt.relation_key(self.nodes[_get(desired, "ref_unique_id")]).lower()
        catalog_ref = str(_get(current, "ref_unique_id")).removeprefix("table.").lower()
        return desired_ref == catalog_ref and _lower(
            _get(desired, "referenced_columns")
        ) == _lower(_get(current, "referenced_columns"))

    def same_check(self, desired, current, previous_checks):
        expression = _get(desired, "expression")
        if _get(self.caps, "constraint_names"):
            key = self.name_key(_get(desired, "name"))
            if key != self.name_key(_get(current, "name")):
                return False
            old = previous_checks.get(key)
            return old is None or self.equivalent(old, expression)
        return self.equivalent(expression, _get(current, "expression"))

    def constraints(self, node, cnode, rk, previous):
        entity_modes = self.modes.get(_get(node, "unique_id"), {})
        desired = self.declared(node) + [
            ("check", k) for k in self.dialect.accepted_value_checks(node)
        ]
        catalog = self.declared(cnode)
        used = [False] * len(catalog)
        previous_list = [] if previous is None else list(_get(previous, "checks")) + list(
            self.dialect.accepted_value_checks(previous)
        )
        previous_checks = {
            self.name_key(_get(k, "name")): _get(k, "expression") for k in previous_list
        }
        unvalidated = {
            str(n).lower()
            for n in (_get(cnode, "meta") or {}).get("unvalidated_constraints", [])
        }

        def match(kind, d):
            for i, (catalog_kind, c) in enumerate(catalog):
                if not used[i] and catalog_kind == kind and self.same(kind, d, c, previous_checks):
                    used[i] = True
                    return c
            return None

        adds = []
        for kind, d in desired:
            mode = entity_modes.get(_get(d, "name"))
            if mode not in _DECLARED:
                continue
            c = match(kind, d)
            if c is None:
                adds.append((kind, d, mode))
                continue
            catalog_name = _get(c, "name")
            if mode == "native" and kind in ("check", "foreign_key") and str(
                catalog_name
            ).lower() in unvalidated:
                self.add(
                    "validate_constraint", node, rk,
                    f"validate {kind} {catalog_name} on {rk}", {"name": catalog_name},
                    constraint=_get(d, "name"), constraint_kind=kind,
                )
        if not _get(self.caps, "drop_constraint"):
            for kind, d in desired:
                if entity_modes.get(_get(d, "name")) == "test":
                    match(kind, d)

        dropped = []
        for (kind, c), kept in zip(catalog, used):
            if kept:
                continue
            name = _get(c, "name")
            detail = {"name": name}
            message = f"drop {kind} {name} on {rk}"
            if kind == "check":
                expression = _get(c, "expression")
                detail["expression"] = expression
                message = f"drop check {name} on {rk}: {expression}"
                dropped.append((name, expression))
            self.add(
                "drop_constraint", node, rk, message, detail,
                constraint=name, constraint_kind=kind,
            )
        dropped.sort(key=lambda pair: pair[0])

        for kind, d, mode in adds:
            name = _get(d, "name")
            detail = {"mode": mode}
            message = f"add {kind} {name} on {rk}"
            if kind == "check":
                expression = _get(d, "expression")
                detail["expression"] = expression
                message = f"add check {name} on {rk}: {expression}"
                if mode == "native":
                    widened = self.widens(expression, dropped, unvalidated)
                    if widened is not None:
                        detail["widens"] = widened
            self.add(
                "add_constraint", node, rk, message, detail,
                constraint=name, constraint_kind=kind,
            )

    def widens(self, expression, dropped, unvalidated):
        new = self.in_list(expression)
        if new is None:
            return None
        for name, old_expression in dropped:
            old = None if str(name).lower() in unvalidated else self.in_list(old_expression)
            if old is not None and old[0] == new[0] and old[1] <= new[1]:
                return name
        return None

    # -- indexes -----------------------------------------------------------

    def indexes(self, node, cnode, rk):
        remaining = {self.name_key(_get(i, "name")): i for i in _get(cnode, "indexes")}
        for index in _get(node, "indexes"):
            current = remaining.pop(self.name_key(_get(index, "name")), None)
            if current is not None and _lower(_get(index, "columns")) == _lower(
                _get(current, "columns")
            ):
                continue
            if current is not None:
                self.drop_index(node, rk, current)
            name = _get(index, "name")
            self.add(
                "add_index", node, rk, f"add index {name} on {rk}", {},
                constraint=name, constraint_kind="index",
            )
        for current in remaining.values():
            self.drop_index(node, rk, current)

    def drop_index(self, node, rk, current):
        name = _get(current, "name")
        self.add(
            "drop_index", node, rk, f"drop index {name} on {rk}", {"name": name},
            constraint=name, constraint_kind="index",
        )

    # -- grants ------------------------------------------------------------

    @staticmethod
    def grant_pairs(node):
        return {
            (_get(g, "privilege"), role)
            for g in (_get(node, "grants") or [])
            for role in (_get(g, "to") or [])
        }

    def grants(self, node, rk, previous):
        if not _get(self.caps, "grants"):
            return
        desired = self.grant_pairs(node)
        current = self.grant_pairs(previous)
        for privilege, role in sorted(desired - current):
            self.add(
                "grant", node, rk, f"grant {privilege} on {rk} to {role}",
                {"privilege": privilege, "role": role},
            )
        for privilege, role in sorted(current - desired):
            self.add(
                "revoke", node, rk, f"revoke {privilege} on {rk} from {role}",
                {"privilege": privilege, "role": role},
            )


def diff(manifest, catalog, dialect, modes, *, previous=None, repo_root=None):
    """Compare the desired ``manifest`` with the ``catalog`` and return a ChangeSet."""
    mt = _load("manifest_types", repo_root)
    ts = _load("type_system", repo_root)
    return _Differ(manifest, catalog, dialect, modes, previous, mt, ts).run()
