"""Migration planner: turns a diff between a manifest and a catalog into an
ordered, dialect-rendered deployment plan."""

import dataclasses
import importlib.util
import itertools
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_SCHEMA_VERSION = 1

_PHASES = [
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
]

_PHASE_OF = {
    "create_table": ("create_table", 0),
    "rename_table": ("rename", 0),
    "rename_column": ("rename", 1),
    "add_column": ("alter_column", 0),
    "alter_column_type": ("alter_column", 0),
    "alter_column_nullable": ("alter_column", 0),
    "alter_column_default": ("alter_column", 0),
    "rebuild_table": ("rebuild", 0),
    "alter_table_comment": ("metadata", 0),
    "alter_column_comment": ("metadata", 0),
    "grant": ("metadata", 0),
    "revoke": ("metadata", 0),
    "add_index": ("index", 0),
    "drop_column": ("drop", 1),
    "drop_table": ("drop", 2),
}

_ADD_CONSTRAINT_SUB = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}

_BLOCKING = {
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}

_CREATED_SKIP = {"add_index", "alter_table_comment", "alter_column_comment"}

_DECLARED = ("native", "informational")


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
    metadata: Dict[str, Any]
    project_name: Optional[str]
    target_name: Optional[str]
    adapter_type: Optional[str]
    steps: List[PlanStep]
    summary: Dict[str, int]
    has_destructive: bool
    enforcement: Dict[str, Dict[str, str]]
    warnings: List[str]
    unmanaged: List[str]


@dataclass
class StepGroup:
    first: int
    last: int
    label: str
    kind: str
    classification: str
    unique_id: Optional[str]
    description: str
    steps: list


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _dep(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _named(items, name):
    return next(x for x in items if _get(x, "name") == name)


def _reason(c):
    return {
        "kind": c["kind"],
        "column": c["column"],
        "constraint": c["constraint"],
        "constraint_kind": c["constraint_kind"],
        "detail": dict(c["detail"]),
        "message": c["message"],
    }


def _fk_matches(item, uid, fk):
    if item is fk or item == fk:
        return True
    if isinstance(item, (tuple, list)):
        vals = list(item)
    elif isinstance(item, dict):
        vals = list(item.values())
    else:
        vals = list(getattr(item, "__dict__", {}).values())
    return uid in vals and (_get(fk, "name") in vals or fk in vals)


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _dep(repo_root, "dialect-core", "dialect_core")
    dg = _dep(repo_root, "dependency-graph", "dependency_graph")
    de = _dep(repo_root, "diff-engine", "diff_engine")
    mt = _dep(repo_root, "manifest-types", "manifest_types")
    unsupported = dc.UnsupportedOperation
    dialect.bind(manifest)
    dname = _get(dialect, "name")
    caps = _get(dialect, "capabilities")

    # R-PLAN-001: enforcement and physical validation
    strict = strict or bool(_get(manifest, "defaults").get("strict_constraints", False))
    phys_key = _get(dialect, "variant") or dname
    nodes = _get(manifest, "nodes")
    entities = [(uid, n) for uid, n in nodes.items() if _get(n, "resource_type") == "entity"]
    modes = {}
    errors = []
    for uid, node in entities:
        res = dc.resolve_enforcement(node, caps, strict=strict)
        modes[uid] = dict(_get(res, "modes"))
        msgs = list(_get(res, "errors")) + list(
            dialect.validate_physical(_get(node, "physical").get(phys_key, {}))
        )
        errors.extend(f"{uid}: {m}" for m in msgs)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002: diff
    cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    raw_changes = list(_get(cs, "changes"))
    warnings = list(_get(cs, "warnings"))
    unmanaged = list(_get(cs, "unmanaged"))
    planner_warnings = []

    # R-PLAN-006: selection
    planned_uids = [uid for uid, _ in entities]
    if select is not None:
        sel = set(select)
        if any(_get(c, "kind") == "drop_table" for c in raw_changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        raw_changes = [
            c for c in raw_changes
            if _get(c, "kind") != "drop_table" and _get(c, "unique_id") in sel
        ]
        planned_uids = [uid for uid in planned_uids if uid in sel]

    changes = []
    for i, c in enumerate(raw_changes):
        changes.append({
            "kind": _get(c, "kind"),
            "unique_id": _get(c, "unique_id"),
            "relation_key": _get(c, "relation_key"),
            "classification": _get(c, "classification"),
            "column": _get(c, "column"),
            "constraint": _get(c, "constraint"),
            "constraint_kind": _get(c, "constraint_kind"),
            "detail": dict(_get(c, "detail")),
            "message": _get(c, "message"),
            "seq": i,
        })

    add_keys = {
        (_get(nodes[c["unique_id"]], "schema").lower(), c["constraint"].lower())
        for c in changes if c["kind"] == "add_index"
    }
    for c in changes:
        c["replaced"] = c["kind"] == "drop_index" and (
            _get(nodes[c["unique_id"]], "schema").lower(),
            c["detail"]["name"].lower(),
        ) in add_keys

    pos = {uid: i for i, uid in enumerate(dg.deploy_order(manifest))}
    cyclic = list(dg.cyclic_foreign_keys(manifest))
    cat_nodes = _get(catalog, "nodes")
    cat_by_rk = {mt.relation_key(n).lower(): n for n in cat_nodes.values()}

    counter = itertools.count()

    def mk(phase, sub, uid, seq, kind, cls, rk, desc, reasons, sqls, warn=None):
        ent = pos[uid] if phase in ("create_table", "alter_column") else 0
        return {
            "key": (_PHASES.index(phase), sub, ent, seq, next(counter)),
            "phase": phase, "kind": kind, "classification": cls, "unique_id": uid,
            "relation_key": rk, "description": desc, "reasons": reasons,
            "sqls": list(sqls), "warn": warn,
        }

    def slot(c):
        k = c["kind"]
        if k == "drop_constraint":
            return ("drop_constraint", 0 if c["constraint_kind"] == "foreign_key" else 1)
        if k == "drop_index":
            return ("drop_constraint", 2) if c["replaced"] else ("drop", 0)
        if k == "add_constraint":
            return ("add_constraint", _ADD_CONSTRAINT_SUB[c["constraint_kind"]])
        return _PHASE_OF[k]

    def change_item(c, sqls, warn=None):
        phase, sub = slot(c)
        return mk(phase, sub, c["unique_id"], c["seq"], c["kind"], c["classification"],
                  c["relation_key"], c["message"], [_reason(c)], sqls, warn)

    def constraint_obj(desired, name):
        candidates = (
            [_get(desired, "primary_key")]
            + list(_get(desired, "unique_keys"))
            + list(_get(desired, "foreign_keys"))
            + list(_get(desired, "checks"))
            + list(dialect.accepted_value_checks(desired))
        )
        return _named(candidates, name)

    def old_column(cat, col):
        names = {_get(col, "name").lower(), (_get(col, "renamed_from") or _get(col, "name")).lower()}
        return next((x for x in _get(cat, "columns") if _get(x, "name").lower() in names), None)

    def render(c, desired, cat):
        """Return (sqls, add_constraint_warning args or None)."""
        k, d, uid = c["kind"], c["detail"], c["unique_id"]
        if k == "drop_table":
            return dialect.drop_table(cat), None
        if k == "rename_table":
            return dialect.rename_table(cat, d["to"]), None
        if k == "rebuild_table":
            return dialect.rebuild_table(cat, desired, modes[uid]), None
        if k == "drop_column":
            return dialect.drop_column(desired, c["column"]), None
        if k == "rename_column":
            return dialect.rename_column(desired, d["from"], d["to"]), None
        if k == "alter_table_comment":
            return dialect.comment_table(desired), None
        if k == "add_constraint":
            obj = constraint_obj(desired, c["constraint"])
            mode = modes[uid][c["constraint"]]
            args = (desired, c["constraint_kind"], obj, mode)
            return dialect.add_constraint(*args), args
        if k == "drop_constraint":
            return dialect.drop_constraint(cat, c["constraint_kind"], d["name"]), None
        if k == "add_index":
            return dialect.create_index(desired, _named(_get(desired, "indexes"), c["constraint"])), None
        if k == "drop_index":
            return dialect.drop_index(cat if c["replaced"] else desired, d["name"]), None
        if k in ("grant", "revoke"):
            g = mt.Grant(privilege=d["privilege"], to=[d["role"]])
            return getattr(dialect, k)(desired, g), None
        col = _named(_get(desired, "columns"), c["column"])
        if k == "add_column":
            return dialect.add_column(desired, col), None
        if k == "alter_column_type":
            return dialect.alter_column_type(desired, col, old=old_column(cat, col)), None
        if k == "alter_column_nullable":
            return dialect.alter_column_nullable(desired, col), None
        if k == "alter_column_default":
            return dialect.alter_column_default(desired, col), None
        return dialect.comment_column(desired, col), None

    def fk_drops(cat, uid, rk, seq):
        out = []
        for fk in _get(cat, "foreign_keys"):
            name = _get(fk, "name")
            out.append(mk("drop_constraint", 0, uid, seq, "drop_constraint", "safe", rk,
                          f"drop foreign key {name} on {rk}", [],
                          dialect.drop_constraint(cat, "foreign_key", name)))
        return out

    def catalog_node(desired, tch):
        node = desired
        for c in tch:
            if c["kind"] == "rename_table":
                node = dataclasses.replace(desired, name=c["detail"]["from"])
        return cat_by_rk.get(mt.relation_key(node).lower())

    by_uid = {}
    for c in changes:
        by_uid.setdefault(c["unique_id"], []).append(c)

    items = []
    planned = []
    created = []

    for uid, tch in by_uid.items():
        rk = tch[0]["relation_key"]
        seq0 = tch[0]["seq"]
        kinds = {c["kind"] for c in tch}

        if "create_table" in kinds:
            created.append(uid)
            desired = nodes[uid]
            cyc_fks = [
                fk for fk in _get(desired, "foreign_keys")
                if any(_fk_matches(item, uid, fk) for item in cyclic)
            ]
            local = []
            try:
                for c in tch:
                    if c["kind"] in _CREATED_SKIP:
                        continue
                    if c["kind"] == "create_table":
                        sqls = dialect.create_table(desired, modes[uid], foreign_keys=not cyc_fks)
                    else:
                        sqls = render(c, desired, None)[0]
                    local.append(change_item(c, sqls))
            except unsupported as e:
                errors.append(f"{rk}: {e}")
                continue
            for fk in cyc_fks:
                name = _get(fk, "name")
                mode = modes[uid][name]
                if mode not in _DECLARED:
                    continue
                try:
                    sqls = dialect.add_constraint(desired, "foreign_key", fk, mode)
                except unsupported:
                    errors.append(
                        f"{name}: foreign key cycle cannot be declared on {dname}; "
                        f"set enforcement: test"
                    )
                    continue
                local.append(mk("add_constraint", 3, uid, seq0, "add_constraint", "additive", rk,
                                f"add foreign key {name} on {rk}", [], sqls))
            items.extend(local)
            planned.extend(tch)
            continue

        if "drop_table" in kinds:
            cat = cat_nodes[uid]
            try:
                local = fk_drops(cat, uid, rk, seq0)
                for c in tch:
                    local.append(change_item(c, render(c, None, cat)[0]))
            except unsupported as e:
                errors.append(f"{rk}: {e}")
                continue
            items.extend(local)
            planned.extend(tch)
            continue

        desired = nodes[uid]
        cat = catalog_node(desired, tch)
        diff_rebuild = "rebuild_table" in kinds
        blocks = bool(_get(caps, "index_blocks_alter")) and not diff_rebuild and bool(kinds & _BLOCKING)
        current = None
        local = []
        try:
            if diff_rebuild:
                current = "drop_constraint"
                local.extend(fk_drops(cat, uid, rk, seq0))
            for c in tch:
                if blocks and c["kind"] in ("add_index", "drop_index"):
                    continue
                current = c["kind"]
                sqls, warn = render(c, desired, cat)
                local.append(change_item(c, sqls, None if diff_rebuild else warn))
            if blocks:
                current = "drop_index"
                for idx in _get(cat, "indexes"):
                    name = _get(idx, "name")
                    local.append(mk("drop_constraint", 3, uid, seq0, "drop_index", "safe", rk,
                                    f"drop index {name} on {rk}", [],
                                    dialect.drop_index(cat, name)))
                current = "add_index"
                for idx in _get(desired, "indexes"):
                    name = _get(idx, "name")
                    local.append(mk("index", 0, uid, seq0, "add_index", "safe", rk,
                                    f"create index {name} on {rk}", [],
                                    dialect.create_index(desired, idx)))
        except unsupported:
            reason = f"{current} not supported on {dname}"
            message = f"rebuild {rk}: {reason} ({'; '.join(c['message'] for c in tch)})"
            rc = {
                "kind": "rebuild_table", "unique_id": uid, "relation_key": rk,
                "classification": "destructive", "column": None, "constraint": None,
                "constraint_kind": None, "detail": {"reason": reason}, "message": message,
                "seq": seq0,
            }
            try:
                local = fk_drops(cat, uid, rk, seq0)
                local.append(mk("rebuild", 0, uid, seq0, "rebuild_table", "destructive", rk,
                                message, [_reason(c) for c in tch],
                                dialect.rebuild_table(cat, desired, modes[uid])))
            except unsupported as e2:
                errors.append(f"{rk}: cannot rebuild on {dname}: {e2}")
                continue
            items.extend(local)
            planned.append(rc)
            planner_warnings.append(f"rebuild {rk}: {reason}")
            continue
        items.extend(local)
        planned.extend(tch)

    if errors:
        raise PlanError(errors)

    # create_schema phase
    schemas = sorted(
        {(_get(nodes[uid], "database"), _get(nodes[uid], "schema")) for uid in created},
        key=lambda p: (p[0] or "", p[1] or ""),
    )
    for i, (db, schema) in enumerate(schemas):
        label = schema if db is None else f"{db}.{schema}"
        items.append({
            "key": (0, 0, 0, i, next(counter)), "phase": "create_schema",
            "kind": "create_schema", "classification": "additive", "unique_id": None,
            "relation_key": None, "description": f"create schema {label}", "reasons": [],
            "sqls": list(dialect.create_schema(schema, database=db)), "warn": None,
        })

    items.sort(key=lambda it: it["key"])

    steps = []
    for it in items:
        for sql in it["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=it["phase"], kind=it["kind"],
                classification=it["classification"], unique_id=it["unique_id"],
                relation_key=it["relation_key"], sql=sql, description=it["description"],
                reasons=[dict(r) for r in it["reasons"]],
            ))

    # R-PLAN-012
    for it in items:
        if it["warn"] is not None:
            msg = dialect.add_constraint_warning(*it["warn"])
            if msg:
                planner_warnings.append(msg)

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
        enforcement={uid: modes[uid] for uid in planned_uids},
        warnings=warnings + planner_warnings,
        unmanaged=unmanaged,
    )


def plan_to_dict(p):
    return dataclasses.asdict(p)


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w", encoding="utf-8") as fh:
        fh.write(render_sql(p))


def read_plan(path):
    if not os.path.isfile(path):
        raise PlanError([f"{path}: plan file not found"])
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    version = d["metadata"].get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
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


def render_sql(p):
    s = p.summary
    blocks = [
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
        f"-- {s['additive']} additive, {s['safe']} safe, {s['destructive']} destructive"
    ]
    groups = group_steps(p.steps)
    for g in groups:
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        lines.extend(f"{_get(st, 'sql')};" for st in g.steps)
        blocks.append("\n".join(lines))
    if not groups:
        blocks.append("-- no changes")
    return "\n\n".join(blocks) + "\n"


def group_steps(steps):
    runs = []
    for st in steps:
        key = (
            _get(st, "description"),
            _get(st, "kind"),
            _get(st, "classification"),
            _get(st, "unique_id"),
        )
        if runs and runs[-1][0] == key:
            runs[-1][1].append(st)
        else:
            runs.append((key, [st]))
    groups = []
    for (description, kind, classification, unique_id), run in runs:
        first = _get(run[0], "index")
        last = _get(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(
            first=first, last=last, label=label, kind=kind,
            classification=classification, unique_id=unique_id,
            description=description, steps=run,
        ))
    return groups
