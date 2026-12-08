"""Migration planner: turns diff changes into an ordered, dialect-rendered plan."""
import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

PHASES = [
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

PHASE_OF = {
    "create_table": "create_table",
    "drop_table": "drop",
    "rename_table": "rename",
    "rename_column": "rename",
    "rebuild_table": "rebuild",
    "add_column": "alter_column",
    "drop_column": "drop",
    "alter_column_type": "alter_column",
    "alter_column_nullable": "alter_column",
    "alter_column_default": "alter_column",
    "alter_table_comment": "metadata",
    "alter_column_comment": "metadata",
    "add_constraint": "add_constraint",
    "drop_constraint": "drop_constraint",
    "add_index": "index",
    "drop_index": "drop",
    "grant": "metadata",
    "revoke": "metadata",
}

RANK_OF = {"rename_column": 1, "drop_column": 1, "drop_table": 2}

BLOCKING = {
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}

CLASSIFICATIONS = ("additive", "safe", "destructive")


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
    steps: list


# ---------------------------------------------------------------- helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _dep_dir(repo_root, slug):
    if repo_root is not None:
        d = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(d):
            return d
    return os.path.join(_tool_root(), "gen", slug)


def _load(repo_root, slug, name):
    base = _dep_dir(repo_root, slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _uid(item):
    if isinstance(item, str):
        return item
    return _get(item, "unique_id")


def _fk_child(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _get(item, "unique_id") or _get(item, "child") or _get(item, "from")


def _change_reason(c):
    return {
        "kind": _get(c, "kind"),
        "column": _get(c, "column"),
        "constraint": _get(c, "constraint"),
        "constraint_kind": _get(c, "constraint_kind"),
        "detail": dict(_get(c, "detail") or {}),
        "message": _get(c, "message"),
    }


def _constraint(dialect, node, kind, name):
    if kind == "primary_key":
        candidates = [node.primary_key]
    elif kind == "unique":
        candidates = list(node.unique_keys)
    elif kind == "foreign_key":
        candidates = list(node.foreign_keys)
    else:
        candidates = list(node.checks) + list(dialect.accepted_value_checks(node))
    return next(k for k in candidates if k is not None and _get(k, "name") == name)


def _render(dialect, mt, c, node, old, mode_map):
    kind = _get(c, "kind")
    detail = _get(c, "detail") or {}
    cname = _get(c, "column")
    kname = _get(c, "constraint")
    ckind = _get(c, "constraint_kind")

    def column():
        return next(x for x in node.columns if x.name == cname)

    def old_column():
        col = column()
        names = {col.name.lower(), (col.renamed_from or "").lower()}
        return next((x for x in old.columns if x.name.lower() in names), None)

    def grant():
        return mt.Grant(privilege=detail["privilege"], to=[detail["role"]])

    renderers = {
        "rename_table": lambda: dialect.rename_table(old, detail["to"]),
        "rename_column": lambda: dialect.rename_column(node, detail["from"], detail["to"]),
        "add_column": lambda: dialect.add_column(node, column()),
        "drop_column": lambda: dialect.drop_column(node, cname),
        "alter_column_type": lambda: dialect.alter_column_type(
            node, column(), old=old_column()
        ),
        "alter_column_nullable": lambda: dialect.alter_column_nullable(node, column()),
        "alter_column_default": lambda: dialect.alter_column_default(node, column()),
        "alter_table_comment": lambda: dialect.comment_table(node),
        "alter_column_comment": lambda: dialect.comment_column(node, column()),
        "add_constraint": lambda: dialect.add_constraint(
            node, ckind, _constraint(dialect, node, ckind, kname), mode_map[kname]
        ),
        "drop_constraint": lambda: dialect.drop_constraint(old, ckind, detail["name"]),
        "add_index": lambda: dialect.create_index(
            node, next(i for i in node.indexes if i.name == kname)
        ),
        "drop_index": lambda: dialect.drop_index(node, detail["name"]),
        "grant": lambda: dialect.grant(node, grant()),
        "revoke": lambda: dialect.revoke(node, grant()),
        "rebuild_table": lambda: dialect.rebuild_table(old, node, mode_map),
    }
    return list(renderers[kind]())


def _rank(c, pos):
    kind = _get(c, "kind")
    if PHASE_OF[kind] in ("create_table", "alter_column"):
        return pos[_get(c, "unique_id")]
    ckind = _get(c, "constraint_kind")
    if kind == "add_constraint":
        return {"check": 1, "foreign_key": 2}.get(ckind, 0)
    if kind == "drop_constraint":
        return 0 if ckind == "foreign_key" else 2
    return RANK_OF.get(kind, 0)


# ---------------------------------------------------------------- plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False,
         repo_root=None):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    try:
        return _plan(manifest, catalog, dialect, dc, previous, select, strict, repo_root)
    except dc.UnsupportedOperation as e:
        raise PlanError([str(e)]) from e


def _plan(manifest, catalog, dialect, dc, previous, select, strict, repo_root):
    de = _load(repo_root, "diff-engine", "diff_engine")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    unsupported = dc.UnsupportedOperation

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _get(caps, "dialect")
    strict_flag = bool(strict or manifest.defaults.get("strict_constraints", False))

    # R-PLAN-001: enforcement and physical validation
    entities = {
        uid: n for uid, n in manifest.nodes.items() if n.resource_type == "entity"
    }
    modes = {}
    errors = []
    physical_key = dialect.variant or dialect.name
    for uid, node in entities.items():
        resolved = dc.resolve_enforcement(node, caps, strict=strict_flag)
        modes[uid] = dict(_get(resolved, "modes"))
        messages = list(_get(resolved, "errors"))
        messages += list(dialect.validate_physical(node.physical.get(physical_key, {})))
        errors.extend(f"{uid}: {m}" for m in messages)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002: diff
    cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    changes = list(_get(cs, "changes"))
    warnings = list(_get(cs, "warnings"))
    unmanaged = list(_get(cs, "unmanaged"))

    # R-PLAN-006: selection
    if select is not None:
        selected = set(select)
        if any(_get(c, "kind") == "drop_table" for c in changes):
            warnings.append("drop_table changes are skipped when selecting")
        changes = [
            c for c in changes
            if _get(c, "kind") != "drop_table" and _get(c, "unique_id") in selected
        ]
        enforcement = {uid: modes[uid] for uid in entities if uid in selected}
    else:
        enforcement = {uid: modes[uid] for uid in entities}

    pos = {_uid(x): i for i, x in enumerate(dg.deploy_order(manifest))}

    relation_key = mt.relation_key
    catalog_by_key = {relation_key(n).lower(): n for n in catalog.nodes.values()}

    def catalog_node(node):
        found = catalog_by_key.get(relation_key(node).lower())
        if found is None and node.renamed_from:
            old_named = copy.copy(node)
            old_named.name = node.renamed_from
            found = catalog_by_key.get(relation_key(old_named).lower())
        return found

    # Existing-table changes grouped by table, in diff order.
    by_table = {}
    for c in changes:
        if _get(c, "kind") not in ("create_table", "drop_table"):
            by_table.setdefault(_get(c, "unique_id"), []).append(c)

    entries = []

    def add(phase, rank, kind, classification, uid, rk, description, sqls, reasons):
        entries.append((PHASES.index(phase), rank, len(entries), {
            "phase": phase,
            "kind": kind,
            "classification": classification,
            "unique_id": uid,
            "relation_key": rk,
            "description": description,
            "sqls": list(sqls),
            "reasons": reasons,
        }))

    def add_fk_drops(uid, rk, fk_drops):
        for fk, sqls in fk_drops:
            add("drop_constraint", 0, "drop_constraint", "safe", uid, rk,
                f"drop foreign key {fk.name} on {rk}", sqls, [])

    # R-PLAN-005: render existing tables, falling back to a rebuild
    rendered = {}
    replaced = {}
    rebuild_reasons = {}
    rebuilt = set()
    final = {}
    rebuild_errors = []
    for uid, table_changes in by_table.items():
        node = entities[uid]
        old = catalog_node(node)
        rk = _get(table_changes[0], "relation_key")
        failed = None
        for c in table_changes:
            try:
                rendered[id(c)] = _render(dialect, mt, c, node, old, modes[uid])
            except unsupported:
                failed = c
                break
        if failed is not None:
            reason = f"{_get(failed, 'kind')} not supported on {dname}"
            joined = "; ".join(_get(x, "message") for x in table_changes)
            rebuild = {
                "kind": "rebuild_table",
                "unique_id": uid,
                "relation_key": rk,
                "classification": "destructive",
                "column": None,
                "constraint": None,
                "constraint_kind": None,
                "detail": {"reason": reason},
                "message": f"rebuild {rk}: {reason} ({joined})",
            }
            rebuild_reasons[id(rebuild)] = [_change_reason(x) for x in table_changes]
            replaced[uid] = rebuild
            warnings.append(f"rebuild {rk}: {reason}")
            table_changes = [rebuild]
        if any(_get(c, "kind") == "rebuild_table" for c in table_changes):
            rebuilt.add(uid)
            try:
                fk_drops = [
                    (fk, dialect.drop_constraint(old, "foreign_key", fk.name))
                    for fk in old.foreign_keys
                ]
                if failed is not None:
                    rendered[id(table_changes[0])] = list(
                        dialect.rebuild_table(old, node, modes[uid])
                    )
            except unsupported as e:
                rebuild_errors.append(f"{rk}: cannot rebuild on {dname}: {e}")
                continue
            add_fk_drops(uid, rk, fk_drops)
        final[uid] = table_changes
    if rebuild_errors:
        raise PlanError(rebuild_errors)

    # R-PLAN-010: tables whose indexes block alteration
    blocked = []
    if _get(caps, "index_blocks_alter"):
        blocked = [
            uid for uid, table_changes in final.items()
            if uid not in rebuilt
            and any(_get(c, "kind") in BLOCKING for c in table_changes)
        ]

    # Planned changes in diff order, rebuilds in place of the replaced changes.
    planned = []
    emitted = set()
    for c in changes:
        kind = _get(c, "kind")
        uid = _get(c, "unique_id")
        if uid in replaced and kind not in ("create_table", "drop_table"):
            if uid not in emitted:
                planned.append(replaced[uid])
                emitted.add(uid)
            continue
        if uid in blocked and kind in ("add_index", "drop_index"):
            continue
        planned.append(c)

    created = [c for c in planned if _get(c, "kind") == "create_table"]
    created_uids = {_get(c, "unique_id") for c in created}

    # R-PLAN-004: foreign keys closing a cycle
    deferred = {
        _fk_child(item) for item in dg.cyclic_foreign_keys(manifest)
    } & created_uids

    # R-PLAN-003: create_schema
    schemas = sorted(
        {(entities[uid].database, entities[uid].schema) for uid in created_uids},
        key=lambda pair: (pair[0] or "", pair[1]),
    )
    for database, schema in schemas:
        name = f"{database}.{schema}" if database else schema
        add("create_schema", 0, "create_schema", "additive", None, None,
            f"create schema {name}", dialect.create_schema(schema, database), [])

    for c in planned:
        kind = _get(c, "kind")
        uid = _get(c, "unique_id")
        rk = _get(c, "relation_key")
        if kind == "create_table":
            sqls = dialect.create_table(
                entities[uid], modes[uid], foreign_keys=uid not in deferred
            )
        elif kind == "drop_table":
            dropped = catalog.nodes[uid]
            add_fk_drops(uid, rk, [
                (fk, dialect.drop_constraint(dropped, "foreign_key", fk.name))
                for fk in dropped.foreign_keys
            ])
            sqls = dialect.drop_table(dropped)
        else:
            sqls = rendered[id(c)]
        reasons = rebuild_reasons.get(id(c)) or [_change_reason(c)]
        add(PHASE_OF[kind], _rank(c, pos), kind, _get(c, "classification"), uid, rk,
            _get(c, "message"), sqls, reasons)

    # Deferred foreign keys of created tables, in deploy order.
    cycle_errors = []
    for c in sorted(created, key=lambda x: pos[_get(x, "unique_id")]):
        uid = _get(c, "unique_id")
        if uid not in deferred:
            continue
        node = entities[uid]
        rk = _get(c, "relation_key")
        for fk in node.foreign_keys:
            mode = modes[uid][fk.name]
            if mode == "test":
                continue
            try:
                sqls = dialect.add_constraint(node, "foreign_key", fk, mode)
            except unsupported:
                cycle_errors.append(
                    f"{fk.name}: foreign key cycle cannot be declared on {dname}; "
                    f"set enforcement: test"
                )
                continue
            add("add_constraint", 3, "add_constraint", "additive", uid, rk,
                f"add deferred foreign key {fk.name} on {rk}", sqls,
                [_change_reason(c)])
    if cycle_errors:
        raise PlanError(cycle_errors)

    # R-PLAN-010: drop and recreate blocking indexes
    for uid in blocked:
        node = entities[uid]
        old = catalog_node(node)
        rk = _get(final[uid][0], "relation_key")
        for idx in old.indexes:
            add("drop_constraint", 1, "drop_index", "safe", uid, rk,
                f"drop index {idx.name} on {rk}", dialect.drop_index(old, idx.name), [])
        for idx in node.indexes:
            add("index", 0, "add_index", "safe", uid, rk,
                f"create index {idx.name} on {rk}", dialect.create_index(node, idx), [])

    entries.sort(key=lambda e: (e[0], e[1], e[2]))
    steps = []
    for _, _, _, entry in entries:
        for sql in entry["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1,
                phase=entry["phase"],
                kind=entry["kind"],
                classification=entry["classification"],
                unique_id=entry["unique_id"],
                relation_key=entry["relation_key"],
                sql=sql,
                description=entry["description"],
                reasons=entry["reasons"],
            ))

    summary = {cls: 0 for cls in CLASSIFICATIONS}
    for group in group_steps(steps):
        summary[group.classification] += 1

    return Plan(
        metadata=mt.new_metadata(),
        project_name=manifest.project_name,
        target_name=manifest.target_name,
        adapter_type=manifest.adapter_type,
        steps=steps,
        summary=summary,
        has_destructive=any(
            _get(c, "classification") == "destructive" for c in planned
        ),
        enforcement=enforcement,
        warnings=warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------- grouping / output


def group_steps(steps):
    runs = []
    for step in steps:
        key = (
            _get(step, "description"),
            _get(step, "kind"),
            _get(step, "classification"),
            _get(step, "unique_id"),
        )
        if runs and runs[-1][0] == key:
            runs[-1][1].append(step)
        else:
            runs.append((key, [step]))
    groups = []
    for key, run in runs:
        first = _get(run[0], "index")
        last = _get(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(
            first=first,
            last=last,
            label=label,
            kind=key[1],
            classification=key[2],
            unique_id=key[3],
            description=key[0],
            steps=run,
        ))
    return groups


def plan_to_dict(p):
    return dataclasses.asdict(p)


def render_sql(p):
    s = p.summary
    header = (
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
        f"-- {s['additive']} additive, {s['safe']} safe, {s['destructive']} destructive"
    )
    blocks = [header]
    groups = group_steps(p.steps)
    for group in groups:
        lines = [f"-- {group.label} {group.classification}: {group.description}"]
        lines.extend(f"{_get(step, 'sql')};" for step in group.steps)
        blocks.append("\n".join(lines))
    if not groups:
        blocks.append("-- no changes")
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
    version = d.get("metadata", {}).get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"unsupported plan dmt_schema_version {version!r} in {path}"])
    steps = [
        PlanStep(
            index=s["index"],
            phase=s["phase"],
            kind=s["kind"],
            classification=s["classification"],
            unique_id=s["unique_id"],
            relation_key=s["relation_key"],
            sql=s["sql"],
            description=s["description"],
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
