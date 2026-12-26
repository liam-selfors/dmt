"""Migration planner: turns a manifest/catalog difference into an ordered,
dialect-rendered deployment plan."""

import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field


PHASES = [
    "create_extension",
    "create_schema",
    "drop_constraint",
    "rename",
    "create_table",
    "alter_column",
    "rebuild",
    "add_constraint",
    "index",
    "metadata",
    "drop",
    "validate",
]
_PHASE_INDEX = {p: i for i, p in enumerate(PHASES)}

_ADD_CONSTRAINT_CATEGORY = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}
_ALTER_KINDS = ("add_column", "alter_column_type", "alter_column_nullable", "alter_column_default")
_BLOCKING_KINDS = ("rename_table", "rename_column", "drop_column", "alter_column_type",
                   "alter_column_nullable")


class PlanError(Exception):
    def __init__(self, messages):
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))

    def __str__(self):
        return "\n".join(self.messages)


@dataclass
class PlanStep:
    index: int = 0
    phase: str = None
    kind: str = None
    classification: str = None
    unique_id: str = None
    relation_key: str = None
    sql: str = ""
    description: str = ""
    reasons: list = field(default_factory=list)


@dataclass
class Plan:
    metadata: dict = field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    steps: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    has_destructive: bool = False
    enforcement: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)


@dataclass
class StepGroup:
    first: int = 0
    last: int = 0
    label: str = ""
    kind: str = None
    classification: str = None
    unique_id: str = None
    description: str = ""
    steps: list = field(default_factory=list)


@dataclass
class _Change:
    kind: str
    unique_id: str
    relation_key: str
    classification: str
    column: str
    constraint: str
    constraint_kind: str
    detail: dict
    message: str
    seq: int


@dataclass
class _Bundle:
    phase: str
    key: tuple
    sqls: list
    kind: str
    classification: str
    unique_id: str
    relation_key: str
    description: str
    reasons: list
    warn: str = None
    vname: str = None
    order: int = 0


# ---------------------------------------------------------------- helpers

def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        path, search = flat, None
    else:
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) and \
            os.path.realpath(existing.__file__) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _reason(ch):
    return {"kind": ch.kind, "column": ch.column, "constraint": ch.constraint,
            "constraint_kind": ch.constraint_kind, "detail": copy.deepcopy(ch.detail),
            "message": ch.message}


def _col(node, name):
    for c in _g(node, "columns") or []:
        if _g(c, "name") == name:
            return c
    return None


def _index(node, name):
    for i in _g(node, "indexes") or []:
        if _g(i, "name") == name:
            return i
    return None


def _spelling(node):
    db = _g(node, "database")
    schema = _g(node, "schema")
    name = _g(node, "name")
    return f"{db}.{schema}.{name}" if db else f"{schema}.{name}"


# ---------------------------------------------------------------- plan

def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _load("dialect_core", "dialect-core", repo_root)
    dg = _load("dependency_graph", "dependency-graph", repo_root)
    de = _load("diff_engine", "diff-engine", repo_root)
    mt = _load("manifest_types", "manifest-types", repo_root)
    Unsupported = dc.UnsupportedOperation

    try:
        aligned = dc.align_names(manifest, catalog, dialect)
    except ValueError as e:
        raise PlanError([str(e)])
    manifest, dialect = aligned[0], aligned[1]

    caps = dialect.capabilities
    dname = _g(caps, "dialect")
    is_pg = dialect.name == "postgres"
    planner_warnings = []

    # R-PLAN-018: case clashes
    cat_nodes_all = _g(catalog, "nodes") or {}
    clash = []
    kept = {}
    for cuid, cnode in cat_nodes_all.items():
        if (_g(cnode, "meta") or {}).get("case_clash"):
            clash.append(_spelling(cnode))
        else:
            kept[cuid] = cnode
    diff_catalog = copy.copy(catalog)
    _set(diff_catalog, "nodes", kept)

    # R-PLAN-019: extensions
    platform = _g(manifest, "platform") or {}
    declared = (platform.get("postgres") or {}).get("extensions") or []
    cat_platform = _g(catalog, "platform")
    to_create = []
    if is_pg:
        installed = ((cat_platform or {}).get("postgres") or {}).get("extensions") or []
        for ext in declared:
            ename = _g(ext, "name")
            eschema = _g(ext, "schema")
            found = next((i for i in installed
                          if str(_g(i, "name")).lower() == str(ename).lower()), None)
            if found is None:
                to_create.append(ext)
            elif eschema and str(_g(found, "schema")).lower() != str(eschema).lower():
                planner_warnings.append(
                    f"extension {ename} is installed in schema {_g(found, 'schema')}, "
                    f"not {eschema}; dmt doesn't move it")
    elif declared:
        planner_warnings.append("extensions in dmt_project.yml are used only on PostgreSQL")

    # R-PLAN-019 / R-PLAN-020: index postgres options
    def entities_of(m):
        return [(u, n) for u, n in (_g(m, "nodes") or {}).items()
                if _g(n, "resource_type") == "entity"]

    if any(_g(i, "postgres") for _, n in entities_of(manifest) for i in _g(n, "indexes") or []):
        manifest = copy.deepcopy(manifest)
        opclasses = ((cat_platform or {}).get("postgres") or {}).get("opclasses") or []
        oc_errors = []

        def resolve(oc, method, iname):
            if oc is None or "." in oc:
                return oc
            found = [o for o in opclasses
                     if str(_g(o, "name")).lower() == oc.lower()
                     and str(_g(o, "method")).lower() == str(method).lower()]
            if any(_g(o, "is_visible") for o in found):
                return oc
            if len(found) == 1:
                return f"{_g(found[0], 'schema')}.{oc}"
            if found:
                listed = ", ".join(f"{_g(o, 'schema')}.{oc}" for o in found)
                oc_errors.append(f"operator class {oc} of index {iname} is in several schemas "
                                 f"({listed}); write the one you mean")
                return oc
            if to_create:
                schemas = [_g(e, "schema") for e in to_create]
                given = [s for s in schemas if s]
                if len(given) == len(schemas) and len(set(given)) == 1:
                    return f"{given[0]}.{oc}"
                if not given:
                    return oc
                oc_errors.append(
                    f"operator class {oc} of index {iname} was not found, and the declared "
                    f"extensions go into different schemas, so dmt can't tell which one "
                    f"provides it; write the one you mean, such as {given[0]}.{oc}")
                return oc
            oc_errors.append(
                f"operator class {oc} for method {method} of index {iname} was not found; "
                f"declare the extension that provides it in dmt_project.yml, or write its "
                f"schema-qualified name")
            return oc

        for _, n in entities_of(manifest):
            for idx in _g(n, "indexes") or []:
                pg = _g(idx, "postgres")
                if not pg:
                    continue
                if not is_pg:
                    _set(idx, "postgres", None)
                    planner_warnings.append(
                        f"index {_g(idx, 'name')} of {mt.relation_key(n)}: its postgres "
                        f"options are not used on {dialect.name}")
                elif cat_platform is not None:
                    new_pg = dict(pg)
                    new_pg["opclass"] = [resolve(oc, pg.get("method"), _g(idx, "name"))
                                         for oc in pg.get("opclass") or []]
                    _set(idx, "postgres", new_pg)
        if oc_errors:
            raise PlanError(oc_errors)

    # R-PLAN-001: enforcement and physical options
    defaults = _g(manifest, "defaults") or {}
    strict_eff = bool(strict or defaults.get("strict_constraints", False))
    pkey = getattr(dialect, "variant", None) or dialect.name
    entities = entities_of(manifest)
    modes = {}
    errs = []
    for uid, n in entities:
        res = dc.resolve_enforcement(n, caps, strict=strict_eff)
        modes[uid] = dict(_g(res, "modes") or {})
        for m in _g(res, "errors") or []:
            errs.append(f"{uid}: {m}")
        for m in dialect.validate_physical((_g(n, "physical") or {}).get(pkey, {})):
            errs.append(f"{uid}: {m}")
    if errs:
        raise PlanError(errs)

    # R-PLAN-002: diff
    dialect.bind(manifest)
    try:
        cs = de.diff(manifest, diff_catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except Unsupported as e:
        raise PlanError([str(e)])
    dialect.bind(manifest)

    changes = []
    for i, c in enumerate(_g(cs, "changes") or []):
        changes.append(_Change(
            kind=_g(c, "kind"), unique_id=_g(c, "unique_id"),
            relation_key=_g(c, "relation_key"), classification=_g(c, "classification"),
            column=_g(c, "column"), constraint=_g(c, "constraint"),
            constraint_kind=_g(c, "constraint_kind"), detail=dict(_g(c, "detail") or {}),
            message=_g(c, "message"), seq=i))

    # R-PLAN-006: selection
    if select is not None:
        sel = set(select)
        if any(c.kind == "drop_table" for c in changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes if c.kind != "drop_table" and c.unique_id in sel]

    # R-PLAN-013: deferred validation
    deferred = defaults.get("constraint_validation", "immediate") == "deferred"
    not_valid_cap = bool(_g(caps, "not_valid"))
    if deferred and not not_valid_cap:
        planner_warnings.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            f"constraints are checked when they are added")
    use_not_valid = deferred and not_valid_cap
    can_drop_constraint = bool(_g(caps, "drop_constraint"))

    dnodes = _g(manifest, "nodes") or {}
    order = [x if isinstance(x, str) else _g(x, "unique_id") for x in dg.deploy_order(manifest)]
    position = {u: i for i, u in enumerate(order)}

    def pos_of(uid):
        return position.get(uid, len(order))

    cyc_children = set()
    for item in dg.cyclic_foreign_keys(manifest):
        if isinstance(item, (tuple, list)):
            cyc_children.add(item[0])
        else:
            cyc_children.add(_g(item, "unique_id"))

    cat_list = [(mt.relation_key(x), x) for x in kept.values()]

    def find_cat(key):
        for k, x in cat_list:
            if k == key:
                return x
        for k, x in cat_list:
            if k.lower() == key.lower():
                return x
        return None

    def schema_of(uid):
        return str(_g(dnodes.get(uid), "schema")).lower()

    adds = {(schema_of(c.unique_id), str(c.constraint).lower())
            for c in changes if c.kind == "add_index"}
    replaced = {c.seq for c in changes if c.kind == "drop_index"
                and (schema_of(c.unique_id), str(c.detail.get("name")).lower()) in adds}

    def place(ch):
        k = ch.kind
        pos = pos_of(ch.unique_id)
        if k == "create_table":
            return "create_table", (pos, ch.seq, 0)
        if k == "rename_table":
            return "rename", (0, ch.seq, 0)
        if k == "rename_column":
            return "rename", (1, ch.seq, 0)
        if k in _ALTER_KINDS:
            return "alter_column", (pos, ch.seq, 0)
        if k == "rebuild_table":
            return "rebuild", (pos, ch.seq, 0)
        if k == "add_constraint":
            return "add_constraint", (_ADD_CONSTRAINT_CATEGORY[ch.constraint_kind], ch.seq, 0)
        if k == "drop_constraint":
            return "drop_constraint", (0 if ch.constraint_kind == "foreign_key" else 1, ch.seq, 0)
        if k == "drop_index":
            if ch.seq in replaced:
                return "drop_constraint", (2, ch.seq, 0)
            return "drop", (0, ch.seq, 0)
        if k == "add_index":
            return "index", (ch.seq, 0, 0)
        if k == "drop_column":
            return "drop", (1, ch.seq, 0)
        if k == "drop_table":
            return "drop", (2, ch.seq, 0)
        if k == "validate_constraint":
            return "validate", None
        return "metadata", (ch.seq, 0, 0)

    def change_bundle(ch, sqls, warn=None):
        phase, key = place(ch)
        vname = ch.detail.get("name") if phase == "validate" else None
        return _Bundle(phase, key, list(sqls), ch.kind, ch.classification, ch.unique_id,
                       ch.relation_key, ch.message, [_reason(ch)], warn=warn, vname=vname)

    def fk_drop_bundles(cn, uid, seq):
        old_key = mt.relation_key(cn)
        out = []
        for j, fk in enumerate(_g(cn, "foreign_keys") or []):
            fname = _g(fk, "name")
            out.append(_Bundle("drop_constraint", (0, seq, j + 1),
                               list(dialect.drop_constraint(cn, "foreign_key", fname)),
                               "drop_constraint", "safe", uid, old_key,
                               f"drop foreign_key {fname} on {old_key}", []))
        return out

    def find_constraint(n, kind, name):
        if kind == "primary_key":
            return _g(n, "primary_key")
        if kind == "unique":
            items = _g(n, "unique_keys") or []
        elif kind == "foreign_key":
            items = _g(n, "foreign_keys") or []
        else:
            items = list(_g(n, "checks") or []) + list(dialect.accepted_value_checks(n))
        return next((k for k in items if _g(k, "name") == name), None)

    def render(ch, n, cn, tch, existing):
        """Returns (sqls, warning, validation) for one change."""
        k = ch.kind
        d = ch.detail
        if k == "rename_table":
            return dialect.rename_table(cn, d["to"]), None, None
        if k == "rename_column":
            return dialect.rename_column(n, d["from"], d["to"]), None, None
        if k == "add_column":
            return dialect.add_column(n, _col(n, ch.column)), None, None
        if k == "drop_column":
            return dialect.drop_column(n, ch.column), None, None
        if k == "alter_column_type":
            c = _col(n, ch.column)
            renamed = any(x.kind == "rename_column"
                          and str(x.detail.get("to")).lower() == str(_g(c, "name")).lower()
                          for x in tch)
            target = _g(c, "renamed_from") if renamed else _g(c, "name")
            old = next((oc for oc in _g(cn, "columns") or []
                        if str(_g(oc, "name")).lower() == str(target).lower()), None)
            return dialect.alter_column_type(n, c, old=old), None, None
        if k == "alter_column_nullable":
            return dialect.alter_column_nullable(n, _col(n, ch.column)), None, None
        if k == "alter_column_default":
            return dialect.alter_column_default(n, _col(n, ch.column)), None, None
        if k == "add_constraint":
            kind = ch.constraint_kind
            cons = find_constraint(n, kind, ch.constraint)
            mode = d.get("mode")
            validation = None
            warn = None
            if existing and use_not_valid and kind in ("check", "foreign_key") and mode == "native":
                sqls = dialect.add_constraint(n, kind, cons, mode, not_valid=True)
                validation = (kind, ch.constraint,
                              list(dialect.validate_constraint(n, kind, ch.constraint)))
            else:
                sqls = dialect.add_constraint(n, kind, cons, mode)
            if existing:
                warn = dialect.add_constraint_warning(n, kind, cons, mode)
            return sqls, warn, validation
        if k == "drop_constraint":
            return dialect.drop_constraint(cn, ch.constraint_kind, d["name"]), None, None
        if k == "validate_constraint":
            return dialect.validate_constraint(n, ch.constraint_kind, d["name"]), None, None
        if k == "add_index":
            return dialect.create_index(n, _index(n, ch.constraint)), None, None
        if k == "drop_index":
            return dialect.drop_index(cn if ch.seq in replaced else n, d["name"]), None, None
        if k == "alter_table_comment":
            return dialect.comment_table(n), None, None
        if k == "alter_column_comment":
            return dialect.comment_column(n, _col(n, ch.column)), None, None
        if k in ("grant", "revoke"):
            g = mt.Grant(privilege=d["privilege"], to=[d["role"]])
            return getattr(dialect, k)(n, g), None, None
        # rebuild_table requested by the diff
        old = cn
        ren = next((x for x in tch if x.kind == "rename_table"), None)
        if ren is not None:
            old = copy.copy(cn)
            _set(old, "name", ren.detail["to"])
        return dialect.rebuild_table(old, n, modes[ch.unique_id]), None, None

    def fk_description(ch, n, cn):
        cfk = next(fk for fk in _g(cn, "foreign_keys") or [] if _g(fk, "name") == ch.detail.get("name"))
        cols = list(_g(cfk, "columns") or [])
        ref_key = mt.relation_key(cat_nodes_all[_g(cfk, "ref_unique_id")])
        name = _g(cfk, "name")
        for dfk in _g(n, "foreign_keys") or []:
            dref = dnodes.get(_g(dfk, "ref_unique_id"))
            if [str(c).lower() for c in _g(dfk, "columns") or []] == [str(c).lower() for c in cols] \
                    and dref is not None and mt.relation_key(dref).lower() == ref_key.lower():
                name = _g(dfk, "name")
                break
        return f"{name} ({', '.join(cols)}) to {ref_key}"

    def rebuild_is_safe(tch, n):
        def ident(c):
            return bool(_g(_col(n, c.column), "identity"))
        widens = {c.detail.get("widens") for c in tch
                  if c.kind == "add_constraint" and c.detail.get("widens")}
        trigger = any((c.kind == "add_constraint" and c.detail.get("widens"))
                      or (c.kind == "add_column" and ident(c))
                      or (c.kind == "drop_constraint" and c.constraint_kind == "foreign_key")
                      for c in tch)

        def ok(c):
            if c.kind == "add_constraint":
                return bool(c.detail.get("widens"))
            if c.kind == "drop_constraint":
                return c.detail.get("name") in widens or c.constraint_kind == "foreign_key"
            if c.kind == "add_column":
                return not c.detail.get("requires_empty_table") or ident(c)
            return c.kind in ("alter_table_comment", "alter_column_comment")

        return trigger and all(ok(c) for c in tch)

    bundles = []
    errors = []

    by_uid = {}
    for c in changes:
        by_uid.setdefault(c.unique_id, []).append(c)
    created = {c.unique_id for c in changes if c.kind == "create_table"}

    for uid, tch in by_uid.items():
        if uid in created:
            n = dnodes[uid]
            new_key = mt.relation_key(n)
            pending = []
            try:
                for ch in tch:
                    if ch.kind != "create_table":
                        pending.append(change_bundle(ch, render(ch, n, None, tch, False)[0]))
                        continue
                    deferred_fks = uid in cyc_children
                    pending.append(change_bundle(
                        ch, dialect.create_table(n, modes[uid], foreign_keys=not deferred_fks)))
                    if not deferred_fks:
                        continue
                    for j, fk in enumerate(_g(n, "foreign_keys") or []):
                        mode = modes[uid].get(_g(fk, "name"))
                        if mode not in ("native", "informational"):
                            continue
                        try:
                            sqls = dialect.add_constraint(n, "foreign_key", fk, mode)
                        except Unsupported:
                            errors.append(f"{_g(fk, 'name')}: foreign key cycle cannot be declared "
                                          f"on {dname}; set enforcement: test")
                            continue
                        pending.append(_Bundle("add_constraint", (3, pos_of(uid), j), list(sqls),
                                               "add_constraint", "additive", uid, new_key,
                                               f"add foreign_key {_g(fk, 'name')} on {new_key}", []))
            except Unsupported as e:
                errors.append(f"{tch[0].relation_key}: {e}")
                continue
            bundles.extend(pending)
            continue

        if any(c.kind == "drop_table" for c in tch):
            for ch in tch:
                cn = kept[uid]
                try:
                    pending = fk_drop_bundles(cn, uid, ch.seq) if can_drop_constraint else []
                    pending.append(change_bundle(ch, dialect.drop_table(cn)))
                except Unsupported as e:
                    errors.append(f"{ch.relation_key}: {e}")
                    continue
                bundles.extend(pending)
            continue

        # an existing table
        n = dnodes[uid]
        ren = next((c for c in tch if c.kind == "rename_table"), None)
        if ren is not None:
            tmp = copy.copy(n)
            _set(tmp, "name", ren.detail["from"])
            cn = find_cat(mt.relation_key(tmp))
        else:
            cn = find_cat(mt.relation_key(n))
        new_key = mt.relation_key(n)
        old_key = mt.relation_key(cn)
        r010 = bool(_g(caps, "index_blocks_alter")) and any(
            c.kind in _BLOCKING_KINDS
            or (c.kind == "add_column" and not _g(_col(n, c.column), "nullable", True))
            for c in tch)

        pending = []
        warns_validations = []
        failed = None
        try:
            for ch in tch:
                if r010 and ch.kind in ("add_index", "drop_index"):
                    continue
                if ch.kind == "rebuild_table" and can_drop_constraint:
                    pending.extend(fk_drop_bundles(cn, uid, ch.seq))
                sqls, warn, validation = render(ch, n, cn, tch, True)
                pending.append(change_bundle(ch, sqls, warn))
                if validation is not None:
                    warns_validations.append(validation)
        except Unsupported:
            failed = ch

        if failed is None:
            for vkind, vname, vsqls in warns_validations:
                pending.append(_Bundle("validate", None, vsqls, "validate_constraint", "safe", uid,
                                       new_key, f"validate {vkind} {vname} on {new_key}", [],
                                       vname=vname))
            if r010:
                s0 = tch[0].seq
                for j, idx in enumerate(_g(cn, "indexes") or []):
                    iname = _g(idx, "name")
                    pending.append(_Bundle("drop_constraint", (3, s0, j),
                                           list(dialect.drop_index(cn, iname)), "drop_index",
                                           "safe", uid, old_key, f"drop index {iname} on {old_key}",
                                           []))
                for j, idx in enumerate(_g(n, "indexes") or []):
                    iname = _g(idx, "name")
                    pending.append(_Bundle("index", (s0, 1, j), list(dialect.create_index(n, idx)),
                                           "add_index", "safe", uid, new_key,
                                           f"create index {iname} on {new_key}", []))
            bundles.extend(pending)
            continue

        # R-PLAN-005: rebuild instead
        if failed.kind == "drop_constraint" and failed.constraint_kind == "foreign_key":
            fks = ", ".join(fk_description(c, n, cn) for c in tch
                            if c.kind == "drop_constraint" and c.constraint_kind == "foreign_key")
            reason = (f"{dname} can't drop the foreign key {fks}, so the table is recreated "
                      f"without it and every row is copied")
        else:
            reason = f"{failed.kind} not supported on {dname}"
        rk = tch[0].relation_key
        classification = "safe" if rebuild_is_safe(tch, n) else "destructive"
        message = f"rebuild {rk}: {reason} ({'; '.join(c.message for c in tch)})"
        try:
            pending = fk_drop_bundles(cn, uid, tch[0].seq) if can_drop_constraint else []
            sqls = dialect.rebuild_table(cn, n, modes[uid])
        except Unsupported as e:
            errors.append(f"{rk}: cannot rebuild on {dname}: {e}")
            continue
        pending.append(_Bundle("rebuild", (pos_of(uid), tch[0].seq, 0), list(sqls), "rebuild_table",
                               classification, uid, rk, message, [_reason(c) for c in tch]))
        bundles.extend(pending)
        planner_warnings.append(f"rebuilding {rk}: {reason}")

    if errors:
        raise PlanError(errors)

    # R-PLAN-003: create_schema
    schemas = {}
    for uid in created:
        n = dnodes[uid]
        db = _g(n, "database")
        sc = _g(n, "schema")
        schemas[f"{db}.{sc}" if db else sc] = (sc, db)
    for key in sorted(schemas):
        sc, db = schemas[key]
        bundles.append(_Bundle("create_schema", (key,), list(dialect.create_schema(sc, db)),
                               "create_schema", "additive", None, key, f"create schema {key}", []))

    # R-PLAN-019: create_extension
    for i, ext in enumerate(to_create):
        ename = _g(ext, "name")
        eschema = _g(ext, "schema")
        if eschema:
            sqls = list(dialect.create_schema(eschema)) + list(dialect.create_extension(ename, eschema))
            desc = f"create extension {ename} in schema {eschema}"
        else:
            sqls = list(dialect.create_extension(ename, None))
            desc = f"create extension {ename}"
        if select is not None:
            desc += " (declared in dmt_project.yml, so created whatever --select selects)"
        bundles.append(_Bundle("create_extension", (i, 0, 0), sqls, "create_extension", "additive",
                               None, None, desc, []))

    for i, b in enumerate(bundles):
        b.order = i
    main = sorted((b for b in bundles if b.phase != "validate"),
                  key=lambda b: (_PHASE_INDEX[b.phase], b.key, b.order))
    first_add = {}
    for i, b in enumerate(main):
        if b.phase == "add_constraint":
            first_add.setdefault(b.unique_id, i)
    validations = sorted((b for b in bundles if b.phase == "validate"),
                         key=lambda b: (first_add.get(b.unique_id, len(main)), str(b.vname), b.order))

    steps = []
    for b in main + validations:
        if b.warn:
            planner_warnings.append(b.warn)
        for sql in b.sqls:
            steps.append(PlanStep(index=len(steps) + 1, phase=b.phase, kind=b.kind,
                                  classification=b.classification, unique_id=b.unique_id,
                                  relation_key=b.relation_key, sql=sql, description=b.description,
                                  reasons=copy.deepcopy(b.reasons)))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for g in group_steps(steps):
        summary[g.classification] = summary.get(g.classification, 0) + 1

    enforcement = {uid: modes[uid] for uid, _ in entities if select is None or uid in select}

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_g(manifest, "project_name"),
        target_name=_g(manifest, "target_name"),
        adapter_type=_g(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=list(_g(cs, "warnings") or []) + planner_warnings,
        unmanaged=sorted(list(_g(cs, "unmanaged") or []) + clash),
    )


# ---------------------------------------------------------------- output

def group_steps(steps):
    runs = []
    for s in steps:
        sig = (_g(s, "description"), _g(s, "kind"), _g(s, "classification"), _g(s, "unique_id"))
        if runs and runs[-1][0] == sig:
            runs[-1][1].append(s)
        else:
            runs.append((sig, [s]))
    groups = []
    for sig, run in runs:
        first = _g(run[0], "index")
        last = _g(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(first=first, last=last, label=label, kind=sig[1],
                                classification=sig[2], unique_id=sig[3], description=sig[0],
                                steps=run))
    return groups


def plan_to_dict(p):
    return dataclasses.asdict(p)


def render_sql(p):
    s = p.summary
    header = (f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
              f"-- {s['additive']} additive, {s['safe']} safe, {s['destructive']} destructive")
    blocks = [header]
    groups = group_steps(p.steps)
    if not groups:
        blocks.append("-- no changes")
    for g in groups:
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        lines.extend(f"{_g(st, 'sql')};" for st in g.steps)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w", encoding="utf-8") as f:
        f.write(render_sql(p))


def read_plan(path):
    if not os.path.isfile(path):
        raise PlanError([f"plan file not found: {path}"])
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    version = (d.get("metadata") or {}).get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}; expected 1"])
    steps = [PlanStep(index=s["index"], phase=s["phase"], kind=s["kind"],
                      classification=s["classification"], unique_id=s["unique_id"],
                      relation_key=s["relation_key"], sql=s["sql"], description=s["description"],
                      reasons=s.get("reasons", []))
             for s in d["steps"]]
    return Plan(metadata=d["metadata"], project_name=d["project_name"],
                target_name=d["target_name"], adapter_type=d["adapter_type"], steps=steps,
                summary=d["summary"], has_destructive=d["has_destructive"],
                enforcement=d["enforcement"], warnings=d["warnings"], unmanaged=d["unmanaged"])
