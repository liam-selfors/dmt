"""Migration planner: turns the differences between a manifest and a
target's catalog into an ordered, dialect-rendered deployment plan."""

import importlib.util
import json
import os
import sys
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1
SELECT_WARNING = "drop_table changes are skipped when selecting"
BLOCKING_KINDS = (
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
)
ALTER_KINDS = (
    "add_column",
    "alter_column_type",
    "alter_column_nullable",
    "alter_column_default",
)
CHANGE_FIELDS = (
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
REASON_FIELDS = ("kind", "column", "constraint", "constraint_kind", "detail", "message")
DECLARED_MODES = ("native", "informational")


class PlanError(Exception):
    """Raised when a plan cannot be built or read."""

    def __init__(self, messages):
        self.messages = [str(m) for m in messages]
        super().__init__("\n".join(self.messages))

    def __str__(self):
        return "\n".join(self.messages)


@dataclass
class PlanStep:
    index: int = 0
    phase: str = ""
    kind: str = ""
    classification: str = ""
    unique_id: Optional[str] = None
    relation_key: Optional[str] = None
    sql: str = ""
    description: str = ""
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


# ---------------------------------------------------------------------------
# helpers


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return current
        current = parent


def _load(slug, module_name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not base or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    package = not os.path.isfile(path)
    if package:
        path = os.path.join(base, module_name, "__init__.py")
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name,
        path,
        submodule_search_locations=[os.path.dirname(path)] if package else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _unsupported(exc):
    return any(k.__name__ == "UnsupportedOperation" for k in type(exc).__mro__)


def _change_dict(change):
    out = {name: _get(change, name) for name in CHANGE_FIELDS}
    out["detail"] = dict(out["detail"] or {})
    return out


def _reason(change):
    return {name: change[name] for name in REASON_FIELDS}


def _named(items, name):
    for item in items or []:
        if _get(item, "name") == name:
            return item
    return None


def _name_key(schema, name):
    return ((schema or "").lower(), (name or "").lower())


def _catalog_column(old_node, column):
    names = [n.lower() for n in (_get(column, "name"), _get(column, "renamed_from")) if n]
    for name in names:
        for candidate in _get(old_node, "columns") or []:
            if (_get(candidate, "name") or "").lower() == name:
                return candidate
    return None


def _cyclic_child(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _get(item, "unique_id") or _get(item, "child")


# ---------------------------------------------------------------------------
# planning


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    try:
        return _plan(manifest, catalog, dialect, previous, select, strict, repo_root)
    except Exception as exc:
        if not _unsupported(exc):
            raise
        raise PlanError([str(exc)]) from exc


def _plan(manifest, catalog, dialect, previous, select, strict, repo_root):
    dc = _load("dialect-core", "dialect_core", repo_root)
    de = _load("diff-engine", "diff_engine", repo_root)
    dg = _load("dependency-graph", "dependency_graph", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _get(caps, "dialect")
    nodes = _get(manifest, "nodes") or {}
    defaults = _get(manifest, "defaults") or {}
    strict_mode = bool(strict or _get(defaults, "strict_constraints", False))
    physical_key = _get(dialect, "variant") or _get(dialect, "name")

    # R-PLAN-001: enforcement and physical validation
    modes = {}
    errors = []
    for uid, node in nodes.items():
        if _get(node, "resource_type") != "entity":
            continue
        resolved = dc.resolve_enforcement(node, caps, strict=strict_mode)
        modes[uid] = dict(_get(resolved, "modes") or {})
        messages = list(_get(resolved, "errors") or [])
        physical = _get(node, "physical") or {}
        messages.extend(dialect.validate_physical(_get(physical, physical_key) or {}))
        errors.extend("%s: %s" % (uid, m) for m in messages)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002: differences
    changeset = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    dialect.bind(manifest)
    changes = [_change_dict(c) for c in (_get(changeset, "changes") or [])]
    warnings = list(_get(changeset, "warnings") or [])
    unmanaged = list(_get(changeset, "unmanaged") or [])
    own_warnings = []

    # R-PLAN-006: selection
    if select is not None:
        chosen = set(select)
        if any(c["kind"] == "drop_table" for c in changes):
            own_warnings.append(SELECT_WARNING)
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in chosen]
        enforcement = {u: dict(m) for u, m in modes.items() if u in chosen}
    else:
        enforcement = {u: dict(m) for u, m in modes.items()}

    cat_nodes = _get(catalog, "nodes") or {}
    by_name = {}
    for cnode in cat_nodes.values():
        by_name.setdefault(_name_key(_get(cnode, "schema"), _get(cnode, "name")), cnode)
    old_names = {c["unique_id"]: c["detail"]["from"] for c in changes if c["kind"] == "rename_table"}

    def catalog_node(uid):
        node = nodes[uid]
        return by_name.get(_name_key(_get(node, "schema"), old_names.get(uid, _get(node, "name"))))

    def constraint_of(node, kind, name):
        if kind == "primary_key":
            return _get(node, "primary_key")
        if kind == "unique":
            return _named(_get(node, "unique_keys"), name)
        if kind == "foreign_key":
            return _named(_get(node, "foreign_keys"), name)
        checks = list(_get(node, "checks") or []) + list(dialect.accepted_value_checks(node))
        return _named(checks, name)

    def render(c):
        kind = c["kind"]
        detail = c["detail"]
        uid = c["unique_id"]
        if kind == "drop_table":
            return dialect.drop_table(cat_nodes[uid])
        node = nodes[uid]
        if kind == "rename_table":
            return dialect.rename_table(catalog_node(uid), detail["to"])
        if kind == "rename_column":
            return dialect.rename_column(node, detail["from"], detail["to"])
        if kind == "drop_constraint":
            return dialect.drop_constraint(catalog_node(uid), c["constraint_kind"], detail["name"])
        if kind == "drop_column":
            return dialect.drop_column(node, c["column"])
        if kind == "drop_index":
            return dialect.drop_index(node, detail["name"])
        if kind == "add_index":
            return dialect.create_index(node, _named(_get(node, "indexes"), c["constraint"]))
        if kind == "alter_table_comment":
            return dialect.comment_table(node)
        if kind in ("grant", "revoke"):
            grant = mt.Grant(privilege=detail["privilege"], to=[detail["role"]])
            return getattr(dialect, kind)(node, grant)
        if kind == "add_constraint":
            k = constraint_of(node, c["constraint_kind"], c["constraint"])
            return dialect.add_constraint(node, c["constraint_kind"], k, detail["mode"])
        column = _named(_get(node, "columns"), c["column"])
        if kind == "add_column":
            return dialect.add_column(node, column)
        if kind == "alter_column_type":
            return dialect.alter_column_type(node, column, old=_catalog_column(catalog_node(uid), column))
        if kind == "alter_column_nullable":
            return dialect.alter_column_nullable(node, column)
        if kind == "alter_column_default":
            return dialect.alter_column_default(node, column)
        return dialect.comment_column(node, column)

    # render every change; note tables whose changes cannot be rendered
    rendered = {}
    failed = {}
    for i, c in enumerate(changes):
        if c["kind"] in ("create_table", "rebuild_table"):
            continue
        try:
            rendered[i] = list(render(c))
        except Exception as exc:
            if not _unsupported(exc):
                raise
            failed.setdefault(c["unique_id"], c["kind"])

    # R-PLAN-005: replace the changes of failing tables by one rebuild
    planned = []  # entries: [change, reasons, sqls, catalog fk drops]
    rebuilt = set()
    for i, c in enumerate(changes):
        uid = c["unique_id"]
        if uid not in failed:
            planned.append([c, [_reason(c)], rendered.get(i), []])
            continue
        if uid in rebuilt:
            continue
        rebuilt.add(uid)
        replaced = [x for x in changes if x["unique_id"] == uid]
        reason = "%s not supported on %s" % (failed[uid], dname)
        rk = c["relation_key"]
        message = "rebuild %s: %s (%s)" % (rk, reason, "; ".join(x["message"] for x in replaced))
        rebuild = {
            "kind": "rebuild_table",
            "unique_id": uid,
            "relation_key": rk,
            "classification": "destructive",
            "column": None,
            "constraint": None,
            "constraint_kind": None,
            "detail": {"reason": reason},
            "message": message,
        }
        own_warnings.append("rebuilding %s: %s" % (rk, reason))
        planned.append([rebuild, [_reason(x) for x in replaced], None, []])

    # R-PLAN-010: tables whose indexes block alterations
    blocked = {}
    if _get(caps, "index_blocks_alter"):
        for entry in planned:
            if entry[0]["kind"] in BLOCKING_KINDS:
                blocked.setdefault(entry[0]["unique_id"], entry[0]["relation_key"])
        planned = [
            e for e in planned
            if not (e[0]["kind"] in ("add_index", "drop_index") and e[0]["unique_id"] in blocked)
        ]

    # render rebuilds, including the catalog foreign key drops before them
    rebuild_errors = []
    for entry in planned:
        c = entry[0]
        if c["kind"] != "rebuild_table":
            continue
        uid = c["unique_id"]
        old = catalog_node(uid)
        try:
            fk_drops = [
                (_get(fk, "name"), list(dialect.drop_constraint(old, "foreign_key", _get(fk, "name"))))
                for fk in (_get(old, "foreign_keys") or [])
            ]
            body = list(dialect.rebuild_table(old, nodes[uid], modes[uid]))
        except Exception as exc:
            if not _unsupported(exc):
                raise
            rebuild_errors.append("%s: cannot rebuild on %s: %s" % (c["relation_key"], dname, exc))
            continue
        entry[2] = body
        entry[3] = fk_drops
    if rebuild_errors:
        raise PlanError(rebuild_errors)

    order_pos = {u: n for n, u in enumerate(dg.deploy_order(manifest))}
    created_entries = {e[0]["unique_id"]: e for e in planned if e[0]["kind"] == "create_table"}
    created = sorted(created_entries, key=lambda u: order_pos[u])

    # R-PLAN-004: foreign keys closing a cycle
    deferred = set()
    for item in dg.cyclic_foreign_keys(manifest):
        child = _cyclic_child(item)
        if child in created_entries:
            deferred.add(child)

    steps = []

    def emit(phase, kind, classification, uid, rk, sqls, description, reasons):
        for sql in sqls:
            steps.append(PlanStep(
                index=len(steps) + 1,
                phase=phase,
                kind=kind,
                classification=classification,
                unique_id=uid,
                relation_key=rk,
                sql=sql,
                description=description,
                reasons=list(reasons),
            ))

    def emit_change(phase, entry, sqls=None):
        c = entry[0]
        emit(phase, c["kind"], c["classification"], c["unique_id"], c["relation_key"],
             entry[2] if sqls is None else sqls, c["message"], entry[1])

    def of_kinds(kinds):
        return [e for e in planned if e[0]["kind"] in kinds]

    def fk_drop_description(name, rk):
        return "drop foreign key %s on %s" % (name, rk)

    # create_schema
    schemas = sorted(
        {(_get(nodes[u], "database"), _get(nodes[u], "schema")) for u in created},
        key=lambda p: (p[0] or "", p[1] or ""),
    )
    for database, schema in schemas:
        emit("create_schema", "create_schema", "additive", None, None,
             list(dialect.create_schema(schema, database)),
             "create schema " + ".".join(x for x in (database, schema) if x), [])

    # drop_constraint: foreign keys first
    for entry in planned:
        c = entry[0]
        if c["kind"] == "drop_constraint" and c["constraint_kind"] == "foreign_key":
            emit_change("drop_constraint", entry)
        elif c["kind"] == "drop_table":
            old = cat_nodes[c["unique_id"]]
            for fk in _get(old, "foreign_keys") or []:
                name = _get(fk, "name")
                emit("drop_constraint", "drop_constraint", "safe", c["unique_id"], c["relation_key"],
                     list(dialect.drop_constraint(old, "foreign_key", name)),
                     fk_drop_description(name, c["relation_key"]), [])
        elif c["kind"] == "rebuild_table":
            for name, sqls in entry[3]:
                emit("drop_constraint", "drop_constraint", "safe", c["unique_id"], c["relation_key"],
                     sqls, fk_drop_description(name, c["relation_key"]), [])
    for uid, rk in blocked.items():
        old = catalog_node(uid)
        for ix in _get(old, "indexes") or []:
            name = _get(ix, "name")
            emit("drop_constraint", "drop_index", "safe", uid, rk,
                 list(dialect.drop_index(old, name)), "drop index %s on %s" % (name, rk), [])
    for entry in of_kinds(("drop_constraint",)):
        if entry[0]["constraint_kind"] != "foreign_key":
            emit_change("drop_constraint", entry)

    # rename: tables, then columns
    for entry in of_kinds(("rename_table",)):
        emit_change("rename", entry)
    for entry in of_kinds(("rename_column",)):
        emit_change("rename", entry)

    # create_table, in deploy order
    for uid in created:
        sqls = list(dialect.create_table(nodes[uid], modes[uid], foreign_keys=uid not in deferred))
        emit_change("create_table", created_entries[uid], sqls)

    # alter_column, entities in deploy order
    for entry in sorted(of_kinds(ALTER_KINDS), key=lambda e: order_pos[e[0]["unique_id"]]):
        emit_change("alter_column", entry)

    # rebuild
    for entry in of_kinds(("rebuild_table",)):
        emit_change("rebuild", entry)

    # add_constraint: keys, checks, foreign keys, deferred foreign keys
    for group in (("primary_key", "unique"), ("check",), ("foreign_key",)):
        for entry in of_kinds(("add_constraint",)):
            if entry[0]["constraint_kind"] in group:
                emit_change("add_constraint", entry)
    cycle_errors = []
    for uid in created:
        if uid not in deferred:
            continue
        node = nodes[uid]
        create = created_entries[uid][0]
        rk = create["relation_key"]
        for fk in _get(node, "foreign_keys") or []:
            name = _get(fk, "name")
            mode = modes[uid].get(name)
            if mode not in DECLARED_MODES:
                continue
            try:
                sqls = list(dialect.add_constraint(node, "foreign_key", fk, mode))
            except Exception as exc:
                if not _unsupported(exc):
                    raise
                cycle_errors.append(
                    "%s: foreign key cycle cannot be declared on %s; set enforcement: test" % (name, dname))
                continue
            emit("add_constraint", "add_constraint", "additive", uid, rk, sqls,
                 "add deferred foreign key %s on %s" % (name, rk), [_reason(create)])
    if cycle_errors:
        raise PlanError(cycle_errors)

    # index
    for entry in of_kinds(("add_index",)):
        emit_change("index", entry)
    for uid, rk in blocked.items():
        node = nodes[uid]
        for ix in _get(node, "indexes") or []:
            emit("index", "add_index", "safe", uid, rk, list(dialect.create_index(node, ix)),
                 "create index %s on %s" % (_get(ix, "name"), rk), [])

    # metadata: comments, grants, revokes
    for kinds in (("alter_table_comment", "alter_column_comment"), ("grant",), ("revoke",)):
        for entry in of_kinds(kinds):
            emit_change("metadata", entry)

    # drop: indexes, columns, tables
    for kinds in (("drop_index",), ("drop_column",), ("drop_table",)):
        for entry in of_kinds(kinds):
            emit_change("drop", entry)

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for entry in planned:
        summary[entry[0]["classification"]] += 1

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_get(manifest, "project_name"),
        target_name=_get(manifest, "target_name"),
        adapter_type=_get(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=summary["destructive"] > 0,
        enforcement=enforcement,
        warnings=warnings + own_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------------------
# serialization


def plan_to_dict(p):
    return asdict(p)


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w", encoding="utf-8") as fh:
        fh.write(render_sql(p))


def read_plan(path):
    if not os.path.isfile(path):
        raise PlanError(["plan file not found: %s" % path])
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    version = (data.get("metadata") or {}).get("dmt_schema_version")
    if version != SCHEMA_VERSION:
        raise PlanError(["unsupported dmt_schema_version %r in %s (expected %d)"
                         % (version, path, SCHEMA_VERSION)])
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
            reasons=list(s.get("reasons", [])),
        )
        for s in data["steps"]
    ]
    return Plan(
        metadata=data["metadata"],
        project_name=data["project_name"],
        target_name=data["target_name"],
        adapter_type=data["adapter_type"],
        steps=steps,
        summary=data["summary"],
        has_destructive=data["has_destructive"],
        enforcement=data["enforcement"],
        warnings=data["warnings"],
        unmanaged=data["unmanaged"],
    )


def _run_key(step):
    return (step.description, step.kind, step.classification, step.unique_id)


def _render_group(run):
    if len(run) == 1:
        label = "[%d]" % run[0].index
    else:
        label = "[%d-%d]" % (run[0].index, run[-1].index)
    lines = ["-- %s %s: %s" % (label, run[0].classification, run[0].description)]
    lines.extend(step.sql + ";" for step in run)
    return "\n".join(lines)


def render_sql(p):
    summary = p.summary
    header = "\n".join([
        "-- dmt plan for %s on %s (%s)" % (p.project_name, p.target_name, p.adapter_type),
        "-- %d additive, %d safe, %d destructive"
        % (summary["additive"], summary["safe"], summary["destructive"]),
    ])
    if not p.steps:
        return header + "\n\n-- no changes\n"
    groups = []
    run = []
    for step in p.steps:
        if run and _run_key(run[-1]) != _run_key(step):
            groups.append(_render_group(run))
            run = []
        run.append(step)
    groups.append(_render_group(run))
    return header + "\n\n" + "\n\n".join(groups) + "\n"
