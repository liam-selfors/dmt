"""Migration planner: turns the differences between a manifest and a target's
catalog into an ordered, dialect-rendered deployment plan."""

import copy
import dataclasses
import importlib.util
import json
import os
import sys
from typing import Any, List, Optional

PHASES = (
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
)
_DEPLOY_PHASES = ("create_table", "alter_column", "rebuild")
_BLOCKING = (
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
)
_SIMPLE_PHASE = {
    "create_table": ("create_table", 0),
    "drop_table": ("drop", 2),
    "rename_table": ("rename", 0),
    "rename_column": ("rename", 1),
    "rebuild_table": ("rebuild", 0),
    "add_column": ("alter_column", 0),
    "alter_column_type": ("alter_column", 0),
    "alter_column_nullable": ("alter_column", 0),
    "alter_column_default": ("alter_column", 0),
    "drop_column": ("drop", 1),
    "add_index": ("index", 0),
    "alter_table_comment": ("metadata", 0),
    "alter_column_comment": ("metadata", 0),
    "grant": ("metadata", 0),
    "revoke": ("metadata", 0),
    "validate_constraint": ("validate", 0),
}
_AC_SUB = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}
_CHANGE_FIELDS = (
    "kind",
    "unique_id",
    "relation_key",
    "classification",
    "column",
    "constraint",
    "constraint_kind",
    "detail",
    "message",
)
_REASON_FIELDS = ("kind", "column", "constraint", "constraint_kind", "detail", "message")


class PlanError(Exception):
    def __init__(self, messages):
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


@dataclasses.dataclass
class PlanStep:
    index: int
    phase: str
    kind: str
    classification: str
    unique_id: Optional[str]
    relation_key: str
    sql: str
    description: str
    reasons: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Plan:
    metadata: dict
    project_name: Optional[str]
    target_name: Optional[str]
    adapter_type: Optional[str]
    steps: list
    summary: dict
    has_destructive: bool
    enforcement: dict
    warnings: list
    unmanaged: list


@dataclasses.dataclass
class StepGroup:
    first: int
    last: int
    label: str
    kind: str
    classification: str
    unique_id: Optional[str]
    description: str
    steps: list


# ---------------------------------------------------------------- helpers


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


def _load(slug, name, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    package = not os.path.isfile(path)
    if package:
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    if package:
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _named(items, name):
    for item in items:
        if (_get(item, "name") or "").lower() == (name or "").lower():
            return item
    return None


def _with_name(node, name):
    new = copy.copy(node)
    if isinstance(new, dict):
        new["name"] = name
    else:
        setattr(new, "name", name)
    return new


def _reason(c):
    return {f: c[f] for f in _REASON_FIELDS}


def _entry(phase, sub, kind, cls, uid, rk, desc, reasons, sqls, **extra):
    e = {
        "phase": phase,
        "sub": sub,
        "kind": kind,
        "classification": cls,
        "unique_id": uid,
        "relation_key": rk,
        "description": desc,
        "reasons": reasons,
        "sqls": list(sqls),
    }
    e.update(extra)
    return e


def _rebuild_safe(tch, node):
    widens = {c["detail"]["widens"] for c in tch
              if c["kind"] == "add_constraint" and "widens" in c["detail"]}

    def identity(c):
        return bool(_get(_named(_get(node, "columns"), c["column"]), "identity"))

    trigger = bool(widens) or any(c["kind"] == "add_column" and identity(c) for c in tch)

    def ok(c):
        k = c["kind"]
        d = c["detail"]
        if k == "add_constraint":
            return "widens" in d
        if k == "drop_constraint":
            return d.get("name") in widens
        if k == "add_column":
            return not d.get("requires_empty_table") or identity(c)
        return k in ("alter_table_comment", "alter_column_comment")

    return trigger and all(ok(c) for c in tch)


# ---------------------------------------------------------------- plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _load("dialect-core", "dialect_core", repo_root)
    de = _load("diff-engine", "diff_engine", repo_root)
    dg = _load("dependency-graph", "dependency_graph", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    unsupported = dc.UnsupportedOperation
    rk = mt.relation_key

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _get(caps, "dialect")
    defaults = _get(manifest, "defaults")
    mnodes = _get(manifest, "nodes")
    cnodes = _get(catalog, "nodes")
    strict_flag = bool(strict or defaults.get("strict_constraints", False))

    # R-PLAN-001
    entity_ids = [u for u, n in mnodes.items() if _get(n, "resource_type") == "entity"]
    phys_key = dialect.variant or dialect.name
    modes = {}
    errors = []
    for uid in entity_ids:
        node = mnodes[uid]
        res = dc.resolve_enforcement(node, caps, strict=strict_flag)
        modes[uid] = dict(_get(res, "modes"))
        errors += [f"{uid}: {e}" for e in _get(res, "errors")]
        phys = _get(node, "physical").get(phys_key, {})
        errors += [f"{uid}: {m}" for m in dialect.validate_physical(phys)]
    if errors:
        raise PlanError(errors)

    # R-PLAN-002
    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except unsupported as exc:
        raise PlanError([str(exc)]) from exc
    dialect.bind(manifest)
    changes = [{f: _get(c, f) for f in _CHANGE_FIELDS} for c in _get(cs, "changes")]
    diff_warnings = list(_get(cs, "warnings"))
    unmanaged = list(_get(cs, "unmanaged"))

    planner_warnings = []
    # R-PLAN-006
    if select is not None:
        selected = set(select)
        had_drop = any(c["kind"] == "drop_table" for c in changes)
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in selected]
        if had_drop:
            planner_warnings.append("drop_table changes are skipped when selecting")
    enforcement = {u: dict(modes[u]) for u in entity_ids if select is None or u in select}

    # R-PLAN-013 setup
    deferred = defaults.get("constraint_validation", "immediate") == "deferred"
    deferred_nv = deferred and bool(_get(caps, "not_valid"))
    if deferred and not _get(caps, "not_valid"):
        planner_warnings.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            "constraints are checked when they are added"
        )

    cat_by_key = {rk(n).lower(): n for n in cnodes.values()}
    renames = {c["unique_id"]: c for c in changes if c["kind"] == "rename_table"}
    col_renames = {
        (c["unique_id"], c["detail"]["to"].lower()): c["detail"]["from"]
        for c in changes if c["kind"] == "rename_column"
    }

    def cat_node(uid):
        if uid in cnodes:
            return cnodes[uid]
        node = mnodes[uid]
        if uid in renames:
            node = _with_name(node, renames[uid]["detail"]["from"])
        return cat_by_key.get(rk(node).lower())

    def table_rk(uid):
        node = mnodes.get(uid)
        return rk(node) if node is not None else rk(cnodes[uid])

    created = {c["unique_id"] for c in changes if c["kind"] == "create_table"}
    dropped = {c["unique_id"] for c in changes if c["kind"] == "drop_table"}
    diff_rebuilt = {c["unique_id"] for c in changes if c["kind"] == "rebuild_table"}

    cyc_children = set()
    for item in dg.cyclic_foreign_keys(manifest):
        child = item[0] if isinstance(item, (tuple, list)) else _get(item, "unique_id")
        if child in created:
            cyc_children.add(child)
    pos = {u: i for i, u in enumerate(dg.deploy_order(manifest))}

    def schema_of(uid):
        node = mnodes.get(uid)
        if node is None:
            node = cat_node(uid)
        return (_get(node, "schema") or "").lower()

    add_index_keys = {
        (schema_of(c["unique_id"]), (c["constraint"] or "").lower())
        for c in changes if c["kind"] == "add_index"
    }

    def is_replaced(c):
        return c["kind"] == "drop_index" and (
            schema_of(c["unique_id"]), c["detail"]["name"].lower()
        ) in add_index_keys

    def change_entry(c, sqls, replaced=False):
        k = c["kind"]
        if k == "drop_constraint":
            phase = ("drop_constraint", 0 if c["constraint_kind"] == "foreign_key" else 1)
        elif k == "add_constraint":
            phase = ("add_constraint", _AC_SUB[c["constraint_kind"]])
        elif k == "drop_index":
            phase = ("drop_constraint", 2) if replaced else ("drop", 0)
        else:
            phase = _SIMPLE_PHASE[k]
        vname = c["detail"].get("name") if k == "validate_constraint" else None
        return _entry(phase[0], phase[1], k, c["classification"], c["unique_id"],
                      c["relation_key"], c["message"], [_reason(c)], sqls, vname=vname)

    def render(c):
        k = c["kind"]
        uid = c["unique_id"]
        d = c["detail"]
        node = mnodes.get(uid)
        if k == "create_table":
            return dialect.create_table(node, modes[uid], foreign_keys=uid not in cyc_children)
        if k == "drop_table":
            return dialect.drop_table(cat_node(uid))
        if k == "rename_table":
            return dialect.rename_table(cat_node(uid), d["to"])
        if k == "rebuild_table":
            old = cat_node(uid)
            if uid in renames:
                old = _with_name(old, renames[uid]["detail"]["to"])
            return dialect.rebuild_table(old, node, modes[uid])
        if k == "drop_column":
            return dialect.drop_column(node, c["column"])
        if k == "rename_column":
            return dialect.rename_column(node, d["from"], d["to"])
        if k == "drop_constraint":
            return dialect.drop_constraint(cat_node(uid), c["constraint_kind"], d["name"])
        if k == "validate_constraint":
            return dialect.validate_constraint(node, c["constraint_kind"], d["name"])
        if k == "add_index":
            return dialect.create_index(node, _named(_get(node, "indexes"), c["constraint"]))
        if k == "drop_index":
            return dialect.drop_index(cat_node(uid) if is_replaced(c) else node, d["name"])
        if k in ("grant", "revoke"):
            g = mt.Grant(privilege=d["privilege"], to=[d["role"]])
            return getattr(dialect, k)(node, g)
        if k == "alter_table_comment":
            return dialect.comment_table(node)
        col = _named(_get(node, "columns"), c["column"])
        if k == "add_column":
            return dialect.add_column(node, col)
        if k == "alter_column_type":
            target = _get(col, "name")
            target = col_renames.get((uid, target.lower()), target)
            old_col = _named(_get(cat_node(uid), "columns"), target)
            return dialect.alter_column_type(node, col, old=old_col)
        if k == "alter_column_nullable":
            return dialect.alter_column_nullable(node, col)
        if k == "alter_column_default":
            return dialect.alter_column_default(node, col)
        return dialect.comment_column(node, col)

    def render_ac(c, plain):
        uid = c["unique_id"]
        node = mnodes[uid]
        ck = c["constraint_kind"]
        name = c["constraint"]
        if ck == "primary_key":
            cands = [x for x in [_get(node, "primary_key")] if x is not None]
        elif ck == "unique":
            cands = _get(node, "unique_keys")
        elif ck == "foreign_key":
            cands = _get(node, "foreign_keys")
        else:
            cands = list(_get(node, "checks")) + list(dialect.accepted_value_checks(node))
        k = _named(cands, name)
        mode = modes[uid].get(name)
        extras = []
        if plain and deferred_nv and ck in ("check", "foreign_key") and mode == "native":
            sqls = dialect.add_constraint(node, ck, k, mode, not_valid=True)
            new = rk(node)
            extras.append(_entry(
                "validate", 0, "validate_constraint", "safe", uid, new,
                f"validate {ck} {name} on {new}", [],
                dialect.validate_constraint(node, ck, name), vname=name))
        else:
            sqls = dialect.add_constraint(node, ck, k, mode)
        e = change_entry(c, sqls)
        if plain:
            e["warn"] = (node, ck, k, mode)
        return [e] + extras

    def render_change(c, plain):
        if c["kind"] == "add_constraint":
            return render_ac(c, plain)
        return [change_entry(c, render(c), is_replaced(c))]

    def fk_drops(uid):
        cat = cat_node(uid)
        old = rk(cat)
        out = []
        for fk in _get(cat, "foreign_keys"):
            n = _get(fk, "name")
            out.append(_entry("drop_constraint", 0, "drop_constraint", "safe", uid, old,
                              f"drop foreign_key {n} on {old}", [],
                              dialect.drop_constraint(cat, "foreign_key", n)))
        return out

    def blocks(c, node):
        if c["kind"] in _BLOCKING:
            return True
        if c["kind"] == "add_column":
            return not _get(_named(_get(node, "columns"), c["column"]), "nullable")
        return False

    table_changes = {}
    for c in changes:
        table_changes.setdefault(c["unique_id"], []).append(c)

    fatal = []
    entries = []
    planned = []
    rebuild_warnings = []
    torder = {}

    for t_index, (uid, tch) in enumerate(table_changes.items()):
        torder[uid] = t_index
        if uid in created or uid in dropped:
            # R-PLAN-015
            try:
                pending = fk_drops(uid) if uid in dropped else []
                for c in tch:
                    pending += render_change(c, False)
            except unsupported as exc:
                fatal.append(f"{table_rk(uid)}: {exc}")
                continue
            if uid in cyc_children:
                # R-PLAN-004
                node = mnodes[uid]
                new = rk(node)
                for fk in _get(node, "foreign_keys"):
                    n = _get(fk, "name")
                    mode = modes[uid].get(n)
                    if mode not in ("native", "informational"):
                        continue
                    try:
                        sqls = dialect.add_constraint(node, "foreign_key", fk, mode)
                    except unsupported:
                        fatal.append(f"{n}: foreign key cycle cannot be declared on {dname}; "
                                     "set enforcement: test")
                        continue
                    pending.append(_entry("add_constraint", 3, "add_constraint", "additive", uid,
                                          new, f"add foreign_key {n} on {new}", [], sqls))
            entries += pending
            planned += tch
            continue

        node = mnodes[uid]
        rebuilt = uid in diff_rebuilt
        affected = (bool(_get(caps, "index_blocks_alter")) and not rebuilt
                    and any(blocks(c, node) for c in tch))
        pending = []
        cur = None
        try:
            if rebuilt:
                cur = "drop_constraint"
                pending += fk_drops(uid)
            for c in tch:
                if affected and c["kind"] in ("add_index", "drop_index"):
                    continue
                cur = c["kind"]
                pending += render_change(c, not rebuilt)
            if affected:
                # R-PLAN-010
                cat = cat_node(uid)
                old = rk(cat)
                new = rk(node)
                cur = "drop_index"
                for idx in _get(cat, "indexes"):
                    n = _get(idx, "name")
                    pending.append(_entry("drop_constraint", 3, "drop_index", "safe", uid, old,
                                          f"drop index {n} on {old}", [],
                                          dialect.drop_index(cat, n)))
                cur = "add_index"
                for idx in _get(node, "indexes"):
                    n = _get(idx, "name")
                    pending.append(_entry("index", 0, "add_index", "safe", uid, new,
                                          f"create index {n} on {new}", [],
                                          dialect.create_index(node, idx)))
        except unsupported:
            # R-PLAN-005 / R-PLAN-016
            reason = f"{cur} not supported on {dname}"
            trk = table_rk(uid)
            msg = f"rebuild {trk}: {reason} ({'; '.join(c['message'] for c in tch)})"
            cls = "safe" if _rebuild_safe(tch, node) else "destructive"
            try:
                pending = fk_drops(uid)
                pending.append(_entry("rebuild", 0, "rebuild_table", cls, uid, trk, msg,
                                      [_reason(c) for c in tch],
                                      dialect.rebuild_table(cat_node(uid), node, modes[uid])))
            except unsupported as exc:
                fatal.append(f"{trk}: cannot rebuild on {dname}: {exc}")
                continue
            rebuild_warnings.append(f"rebuilding {trk}: {reason}")
            entries += pending
            planned.append({"classification": cls})
            continue
        entries += pending
        planned += tch

    if fatal:
        raise PlanError(fatal)

    # create_schema phase
    ordered = []
    schemas = sorted({(_get(mnodes[u], "database") or "", _get(mnodes[u], "schema"))
                      for u in created})
    for db, sch in schemas:
        key = f"{db}.{sch}" if db else sch
        ordered.append(_entry("create_schema", 0, "create_schema", "additive", None, key,
                              f"create schema {key}", [],
                              dialect.create_schema(sch, db or None)))

    for i, e in enumerate(entries):
        e["seq"] = i
    big = len(entries) + len(PHASES)
    nonval = sorted(
        (e for e in entries if e["phase"] != "validate"),
        key=lambda e: (PHASES.index(e["phase"]), e["sub"],
                       pos.get(e["unique_id"], big) if e["phase"] in _DEPLOY_PHASES else 0,
                       e["seq"]))
    ac_pos = {}
    for i, e in enumerate(nonval):
        if e["phase"] == "add_constraint":
            ac_pos.setdefault(e["unique_id"], i)
    val = sorted(
        (e for e in entries if e["phase"] == "validate"),
        key=lambda e: (ac_pos.get(e["unique_id"], big), torder[e["unique_id"]],
                       e["vname"], e["seq"]))
    ordered += nonval + val

    # R-PLAN-012
    ac_warnings = []
    for e in ordered:
        if "warn" in e:
            msg = dialect.add_constraint_warning(*e["warn"])
            if msg:
                ac_warnings.append(msg)

    steps = []
    for e in ordered:
        for sql in e["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=e["phase"], kind=e["kind"],
                classification=e["classification"], unique_id=e["unique_id"],
                relation_key=e["relation_key"], sql=sql, description=e["description"],
                reasons=list(e["reasons"])))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for g in group_steps(steps):
        summary[g.classification] += 1

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_get(manifest, "project_name"),
        target_name=_get(manifest, "target_name"),
        adapter_type=_get(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(c["classification"] == "destructive" for c in planned),
        enforcement=enforcement,
        warnings=diff_warnings + planner_warnings + rebuild_warnings + ac_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------- grouping / io


def group_steps(steps):
    groups = []
    for s in steps:
        key = (_get(s, "description"), _get(s, "kind"), _get(s, "classification"),
               _get(s, "unique_id"))
        g = groups[-1] if groups else None
        if g is not None and (g.description, g.kind, g.classification, g.unique_id) == key:
            g.steps.append(s)
            g.last = _get(s, "index")
            g.label = f"[{g.first}-{g.last}]"
            continue
        idx = _get(s, "index")
        groups.append(StepGroup(first=idx, last=idx, label=f"[{idx}]", kind=key[1],
                                classification=key[2], unique_id=key[3],
                                description=key[0], steps=[s]))
    return groups


def _step_to_dict(s):
    return {
        "index": s.index,
        "phase": s.phase,
        "kind": s.kind,
        "classification": s.classification,
        "unique_id": s.unique_id,
        "relation_key": s.relation_key,
        "sql": s.sql,
        "description": s.description,
        "reasons": s.reasons,
    }


def plan_to_dict(p):
    return {
        "metadata": p.metadata,
        "project_name": p.project_name,
        "target_name": p.target_name,
        "adapter_type": p.adapter_type,
        "steps": [_step_to_dict(s) for s in p.steps],
        "summary": p.summary,
        "has_destructive": p.has_destructive,
        "enforcement": p.enforcement,
        "warnings": p.warnings,
        "unmanaged": p.unmanaged,
    }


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
        lines += [f"{_get(st, 'sql')};" for st in g.steps]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w", encoding="utf-8") as fh:
        fh.write(render_sql(p))


def read_plan(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError as exc:
        raise PlanError([f"plan file not found: {path}"]) from exc
    version = d["metadata"].get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"unsupported dmt_schema_version {version!r} in {path}"])
    steps = [
        PlanStep(
            index=s["index"], phase=s["phase"], kind=s["kind"],
            classification=s["classification"], unique_id=s["unique_id"],
            relation_key=s["relation_key"], sql=s["sql"], description=s["description"],
            reasons=s.get("reasons", []),
        )
        for s in d["steps"]
    ]
    return Plan(
        metadata=d["metadata"],
        project_name=d["project_name"],
        target_name=d["target_name"],
        adapter_type=d["adapter_type"],
        steps=steps,
        summary=d["summary"],
        has_destructive=d["has_destructive"],
        enforcement=d["enforcement"],
        warnings=d["warnings"],
        unmanaged=d["unmanaged"],
    )
