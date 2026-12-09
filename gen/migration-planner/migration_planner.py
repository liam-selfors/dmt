"""Migration planner: turns manifest/catalog differences into an ordered plan."""

import dataclasses
import importlib.util
import itertools
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(repo_root, slug, name):
    base = None
    if repo_root:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.join(base, name)]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

class PlanError(Exception):
    def __init__(self, messages):
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


@dataclass
class PlanStep:
    index: int
    phase: str
    kind: str
    classification: str
    unique_id: Optional[str]
    relation_key: Optional[str]
    sql: str
    description: str
    reasons: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class Plan:
    metadata: Dict[str, Any] = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    steps: List[PlanStep] = field(default_factory=list)
    summary: Dict[str, int] = field(default_factory=dict)
    has_destructive: bool = False
    enforcement: Dict[str, Dict[str, str]] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    unmanaged: List[str] = field(default_factory=list)


@dataclass
class StepGroup:
    first: int
    last: int
    label: str
    kind: str
    classification: str
    unique_id: Optional[str]
    description: str
    steps: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_PHASES = ["create_schema", "drop_constraint", "rename", "create_table",
           "alter_column", "rebuild", "add_constraint", "index", "metadata",
           "drop"]

_PLACE = {
    "drop_constraint": ("drop_constraint", 0),
    "rename_table": ("rename", 0),
    "rename_column": ("rename", 1),
    "create_table": ("create_table", 0),
    "add_column": ("alter_column", 0),
    "alter_column_type": ("alter_column", 0),
    "alter_column_nullable": ("alter_column", 0),
    "alter_column_default": ("alter_column", 0),
    "rebuild_table": ("rebuild", 0),
    "add_constraint": ("add_constraint", 0),
    "add_index": ("index", 0),
    "alter_table_comment": ("metadata", 0),
    "alter_column_comment": ("metadata", 0),
    "grant": ("metadata", 0),
    "revoke": ("metadata", 0),
    "drop_index": ("drop", 0),
    "drop_column": ("drop", 1),
    "drop_table": ("drop", 2),
}

_ADD_SUB = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}

_BLOCK_KINDS = ("rename_table", "rename_column", "drop_column",
                "alter_column_type", "alter_column_nullable")

_CREATED_SKIP = ("add_index", "alter_table_comment", "alter_column_comment")

_REASON_KEYS = ("kind", "column", "constraint", "constraint_kind", "detail",
                "message")


def _change(c):
    return {
        "kind": _g(c, "kind"),
        "unique_id": _g(c, "unique_id"),
        "relation_key": _g(c, "relation_key"),
        "classification": _g(c, "classification"),
        "column": _g(c, "column"),
        "constraint": _g(c, "constraint"),
        "constraint_kind": _g(c, "constraint_kind"),
        "detail": dict(_g(c, "detail") or {}),
        "message": _g(c, "message"),
    }


def _reason(ch):
    return {k: ch[k] for k in _REASON_KEYS}


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------

def plan(manifest, catalog, dialect, *, previous=None, select=None,
         strict=False, repo_root=None):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    try:
        return _plan(manifest, catalog, dialect, previous, select, strict,
                     repo_root, dc)
    except dc.UnsupportedOperation as e:
        raise PlanError([str(e)])


def _plan(manifest, catalog, dialect, previous, select, strict, repo_root, dc):
    de = _load(repo_root, "diff-engine", "diff_engine")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    Unsupported = dc.UnsupportedOperation

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _g(caps, "dialect")
    strict = bool(strict or (_g(manifest, "defaults") or {}).get("strict_constraints"))

    # R-PLAN-001: enforcement and physical validation
    nodes = _g(manifest, "nodes")
    modes = {}
    messages = []
    for uid, node in nodes.items():
        if _g(node, "resource_type") != "entity":
            continue
        res = dc.resolve_enforcement(node, caps, strict=strict)
        modes[uid] = dict(_g(res, "modes"))
        options = (_g(node, "physical") or {}).get(dialect.variant or dialect.name, {})
        msgs = list(_g(res, "errors")) + list(dialect.validate_physical(options))
        messages.extend(f"{uid}: {m}" for m in msgs)
    if messages:
        raise PlanError(messages)

    # R-PLAN-002: diff
    cs = de.diff(manifest, catalog, dialect, modes, previous=previous,
                 repo_root=repo_root)
    changes = [_change(c) for c in (_g(cs, "changes") or [])]
    warnings = list(_g(cs, "warnings") or [])
    unmanaged = list(_g(cs, "unmanaged") or [])
    planner_warnings = []

    # R-PLAN-006: selection
    if select is not None:
        sel = set(select)
        if any(c["kind"] == "drop_table" for c in changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes
                   if c["kind"] != "drop_table" and c["unique_id"] in sel]
        enforcement = {u: m for u, m in modes.items() if u in sel}
    else:
        enforcement = dict(modes)

    cat_nodes = _g(catalog, "nodes")
    cat_by_rk = {mt.relation_key(n).lower(): n for n in cat_nodes.values()}
    order = {u: i for i, u in enumerate(dg.deploy_order(manifest))}

    created = [c["unique_id"] for c in changes if c["kind"] == "create_table"]

    deferred = {}
    for item in dg.cyclic_foreign_keys(manifest):
        if isinstance(item, (tuple, list)):
            child, fk = item[0], item[1]
        else:
            child = _g(item, "unique_id")
            fk = _g(item, "foreign_key", _g(item, "name"))
        name = fk if isinstance(fk, str) else _g(fk, "name")
        if child in created:
            deferred.setdefault(child, []).append(name)

    # -- lookup helpers ----------------------------------------------------
    def column_of(node, name):
        return next(c for c in _g(node, "columns") if _g(c, "name") == name)

    def index_of(node, name):
        return next(i for i in _g(node, "indexes") if _g(i, "name") == name)

    def constraint_of(node, name):
        ks = ([_g(node, "primary_key")] + list(_g(node, "unique_keys"))
              + list(_g(node, "foreign_keys")) + list(_g(node, "checks"))
              + list(dialect.accepted_value_checks(node)))
        return next(k for k in ks if k is not None and _g(k, "name") == name)

    cat_of = {}

    def old_column(uid, c):
        names = {n.lower() for n in (_g(c, "name"), _g(c, "renamed_from")) if n}
        return next((x for x in _g(cat_of[uid], "columns")
                     if _g(x, "name").lower() in names), None)

    def render(ch):
        kind = ch["kind"]
        uid = ch["unique_id"]
        d = ch["detail"]
        col = ch["column"]
        if kind == "drop_table":
            return dialect.drop_table(cat_nodes[uid])
        node = nodes[uid]
        if kind == "create_table":
            return dialect.create_table(node, modes[uid],
                                        foreign_keys=uid not in deferred)
        if kind == "rename_table":
            return dialect.rename_table(cat_of[uid], d["to"])
        if kind == "rename_column":
            return dialect.rename_column(node, d["from"], d["to"])
        if kind == "add_column":
            return dialect.add_column(node, column_of(node, col))
        if kind == "drop_column":
            return dialect.drop_column(node, col)
        if kind == "alter_column_type":
            c = column_of(node, col)
            return dialect.alter_column_type(node, c, old=old_column(uid, c))
        if kind == "alter_column_nullable":
            return dialect.alter_column_nullable(node, column_of(node, col))
        if kind == "alter_column_default":
            return dialect.alter_column_default(node, column_of(node, col))
        if kind == "alter_table_comment":
            return dialect.comment_table(node)
        if kind == "alter_column_comment":
            return dialect.comment_column(node, column_of(node, col))
        if kind == "add_constraint":
            name = ch["constraint"]
            return dialect.add_constraint(node, ch["constraint_kind"],
                                          constraint_of(node, name),
                                          modes[uid][name])
        if kind == "drop_constraint":
            return dialect.drop_constraint(cat_of[uid], ch["constraint_kind"],
                                           d["name"])
        if kind == "add_index":
            return dialect.create_index(node, index_of(node, ch["constraint"]))
        if kind == "drop_index":
            return dialect.drop_index(node, d["name"])
        if kind in ("grant", "revoke"):
            g = mt.Grant(privilege=d["privilege"], to=[d["role"]])
            return getattr(dialect, kind)(node, g)
        return dialect.rebuild_table(cat_of[uid], node, modes[uid])

    # -- item emission -----------------------------------------------------
    items = []
    counter = itertools.count(len(changes))

    def emit(phase, sub, oidx, seq, kind, cls, uid, rk, desc, reasons, stmts,
             warn=None):
        items.append({"key": (_PHASES.index(phase), sub, oidx, seq),
                      "phase": phase, "kind": kind, "classification": cls,
                      "unique_id": uid, "relation_key": rk,
                      "description": desc, "reasons": reasons,
                      "stmts": list(stmts), "warn": warn})

    def emit_change(seq, ch, stmts, warn=None):
        kind = ch["kind"]
        phase, sub = _PLACE[kind]
        if kind == "drop_constraint":
            sub = 0 if ch["constraint_kind"] == "foreign_key" else 1
        if kind == "add_constraint":
            sub = _ADD_SUB[ch["constraint_kind"]]
        oidx = order[ch["unique_id"]] if phase in ("create_table", "alter_column") else 0
        emit(phase, sub, oidx, seq, kind, ch["classification"],
             ch["unique_id"], ch["relation_key"], ch["message"], [_reason(ch)],
             stmts, warn)

    def emit_fk_drops(uid, rk, rendered):
        for fk_name, stmts in rendered:
            emit("drop_constraint", 0, 0, next(counter), "drop_constraint",
                 "safe", uid, rk, f"drop foreign key {fk_name} on {rk}", [],
                 stmts)

    def render_fk_drops(cat):
        return [(_g(fk, "name"),
                 dialect.drop_constraint(cat, "foreign_key", _g(fk, "name")))
                for fk in _g(cat, "foreign_keys")]

    tables = {}
    for i, ch in enumerate(changes):
        tables.setdefault(ch["unique_id"], []).append((i, ch))

    errors = []
    for uid, entries in tables.items():
        kinds = [ch["kind"] for _, ch in entries]
        rk = entries[0][1]["relation_key"]

        if "drop_table" in kinds:
            for i, ch in entries:
                emit_change(i, ch, render(ch))
            emit_fk_drops(uid, rk, render_fk_drops(cat_nodes[uid]))
            continue

        if "create_table" in kinds:
            node = nodes[uid]
            for i, ch in entries:
                if ch["kind"] in _CREATED_SKIP:
                    continue
                emit_change(i, ch, render(ch))
            for name in deferred.get(uid, []):
                mode = modes[uid][name]
                if mode not in ("native", "informational"):
                    continue
                try:
                    stmts = dialect.add_constraint(node, "foreign_key",
                                                   constraint_of(node, name), mode)
                except Unsupported:
                    raise PlanError([f"{name}: foreign key cycle cannot be declared "
                                     f"on {dname}; set enforcement: test"])
                emit("add_constraint", 3, 0, next(counter), "add_constraint",
                     "additive", uid, rk, f"add foreign key {name} on {rk}", [],
                     stmts)
            continue

        # existing table
        node = nodes[uid]
        cat_rk = rk
        for _, ch in entries:
            if ch["kind"] == "rename_table":
                cat_rk = rk.rsplit(".", 1)[0] + "." + ch["detail"]["from"]
        cat = cat_by_rk[cat_rk.lower()]
        cat_of[uid] = cat
        blocked = bool(_g(caps, "index_blocks_alter")) and any(
            k in _BLOCK_KINDS for k in kinds)

        rendered = []
        fk_drops = []
        failing = None
        try:
            if "rebuild_table" in kinds:
                failing = "rebuild_table"
                fk_drops = render_fk_drops(cat)
            for i, ch in entries:
                if blocked and ch["kind"] in ("add_index", "drop_index"):
                    continue
                failing = ch["kind"]
                warn = None
                if ch["kind"] == "add_constraint":
                    name = ch["constraint"]
                    warn = (node, ch["constraint_kind"], constraint_of(node, name),
                            modes[uid][name])
                rendered.append((i, ch, render(ch), warn))
        except Unsupported:
            reason = f"{failing} not supported on {dname}"
            detail_msgs = "; ".join(ch["message"] for _, ch in entries)
            message = f"rebuild {rk}: {reason} ({detail_msgs})"
            try:
                rb_fk = render_fk_drops(cat)
                rb = dialect.rebuild_table(cat, node, modes[uid])
            except Unsupported as e:
                errors.append(f"{rk}: cannot rebuild on {dname}: {e}")
                continue
            emit_fk_drops(uid, rk, rb_fk)
            emit("rebuild", 0, 0, entries[0][0], "rebuild_table", "destructive",
                 uid, rk, message, [_reason(ch) for _, ch in entries], rb)
            planner_warnings.append(f"{rk} will be rebuilt: {reason}")
            continue

        for i, ch, stmts, warn in rendered:
            emit_change(i, ch, stmts, warn)
        emit_fk_drops(uid, rk, fk_drops)
        if blocked:
            for idx in _g(cat, "indexes"):
                name = _g(idx, "name")
                emit("drop_constraint", 2, 0, next(counter), "drop_index", "safe",
                     uid, rk, f"drop index {name} on {rk}", [],
                     dialect.drop_index(cat, name))
            for idx in _g(node, "indexes"):
                name = _g(idx, "name")
                emit("index", 1, 0, next(counter), "add_index", "safe", uid, rk,
                     f"create index {name} on {rk}", [],
                     dialect.create_index(node, idx))

    if errors:
        raise PlanError(errors)

    # create_schema phase
    schemas = sorted({(_g(nodes[u], "database") or "", _g(nodes[u], "schema"))
                      for u in created})
    for db, schema in schemas:
        srk = f"{db}.{schema}" if db else schema
        emit("create_schema", 0, 0, next(counter), "create_schema", "additive",
             None, srk, f"create schema {srk}", [],
             dialect.create_schema(schema, db or None))

    items.sort(key=lambda it: it["key"])
    steps = []
    for it in items:
        if it["warn"] is not None:
            w = dialect.add_constraint_warning(*it["warn"])
            if w:
                planner_warnings.append(w)
        for sql in it["stmts"]:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=it["phase"], kind=it["kind"],
                classification=it["classification"], unique_id=it["unique_id"],
                relation_key=it["relation_key"], sql=sql,
                description=it["description"], reasons=list(it["reasons"])))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for grp in group_steps(steps):
        summary[grp.classification] += 1

    return Plan(
        metadata=dict(mt.new_metadata()),
        project_name=_g(manifest, "project_name"),
        target_name=_g(manifest, "target_name"),
        adapter_type=_g(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=warnings + planner_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------------------
# Grouping, serialization, rendering
# ---------------------------------------------------------------------------

def group_steps(steps):
    runs = []
    for s in steps:
        key = (_g(s, "description"), _g(s, "kind"), _g(s, "classification"),
               _g(s, "unique_id"))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(s)
        else:
            runs.append((key, [s]))
    out = []
    for (desc, kind, cls, uid), run in runs:
        first = _g(run[0], "index")
        last = _g(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        out.append(StepGroup(first=first, last=last, label=label, kind=kind,
                             classification=cls, unique_id=uid,
                             description=desc, steps=run))
    return out


def plan_to_dict(p):
    return dataclasses.asdict(p)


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
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
    steps = [PlanStep(index=s["index"], phase=s["phase"], kind=s["kind"],
                      classification=s["classification"],
                      unique_id=s["unique_id"], relation_key=s["relation_key"],
                      sql=s["sql"], description=s["description"],
                      reasons=s.get("reasons", []))
             for s in d["steps"]]
    return Plan(metadata=d["metadata"], project_name=d["project_name"],
                target_name=d["target_name"], adapter_type=d["adapter_type"],
                steps=steps, summary=d["summary"],
                has_destructive=d["has_destructive"],
                enforcement=d["enforcement"], warnings=d["warnings"],
                unmanaged=d["unmanaged"])


def render_sql(p):
    s = p.summary
    header = (f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
              f"-- {s['additive']} additive, {s['safe']} safe, "
              f"{s['destructive']} destructive\n")
    groups = group_steps(p.steps)
    if not groups:
        return header + "\n-- no changes\n"
    blocks = []
    for grp in groups:
        lines = [f"-- {grp.label} {grp.classification}: {grp.description}"]
        for step in grp.steps:
            lines.append(_g(step, "sql") + ";")
        blocks.append("\n".join(lines))
    return header + "\n" + "\n\n".join(blocks) + "\n"
