"""Migration planner: turns a manifest/catalog diff into an ordered,
dialect-rendered deployment plan."""

import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_DEPS = (
    ("dialect-core", "dialect_core"),
    ("diff-engine", "diff_engine"),
    ("dependency-graph", "dependency_graph"),
    ("manifest-types", "manifest_types"),
)
_SCHEMA_VERSION = 1
_DECLARED = ("native", "informational")
_BLOCKING = (
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
)
_ALTER_COLUMN = (
    "add_column",
    "alter_column_type",
    "alter_column_nullable",
    "alter_column_default",
)
_COMMENTS = ("alter_table_comment", "alter_column_comment")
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
    relation_key: str
    sql: str
    description: str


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


# ---------------------------------------------------------------- helpers


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        search = [os.path.join(base, name)]
        path = os.path.join(base, name, "__init__.py")
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _norm(change):
    c = {k: _g(change, k) for k in _CHANGE_FIELDS}
    c["detail"] = c["detail"] or {}
    c["message"] = c["message"] or ""
    return c


def _named(items, name):
    for item in items or []:
        if _g(item, "name") == name:
            return item
    return None


def _constraint(dialect, node, kind, name):
    if kind == "primary_key":
        candidates = [_g(node, "primary_key")]
    elif kind == "foreign_key":
        candidates = _g(node, "foreign_keys")
    elif kind == "check":
        candidates = list(_g(node, "checks") or []) + list(
            dialect.accepted_value_checks(node)
        )
    else:
        candidates = _g(node, "unique_keys")
    return _named(candidates, name)


def _old_column(cat, col, name):
    cols = _g(cat, "columns")
    return _named(cols, name) or _named(cols, _g(col, "renamed_from"))


def _fk_child(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _g(item, "unique_id") or _g(item, "child")


# ---------------------------------------------------------------- planning


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False,
         repo_root=None):
    deps = {name: _load(repo_root, slug, name) for slug, name in _DEPS}
    unsupported = deps["dialect_core"].UnsupportedOperation
    try:
        return _plan(deps, manifest, catalog, dialect, previous, select, strict,
                     repo_root)
    except unsupported as e:
        raise PlanError([str(e)])


def _plan(deps, manifest, catalog, dialect, previous, select, strict, repo_root):
    dc = deps["dialect_core"]
    de = deps["diff_engine"]
    dg = deps["dependency_graph"]
    mt = deps["manifest_types"]
    unsupported = dc.UnsupportedOperation

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _g(caps, "dialect")
    nodes = _g(manifest, "nodes") or {}
    strict = bool(strict or _g(_g(manifest, "defaults") or {}, "strict_constraints"))

    # R-PLAN-001: enforcement and physical validation
    entities = sorted(
        uid for uid, n in nodes.items() if _g(n, "resource_type") == "entity"
    )
    phys_key = getattr(dialect, "variant", None) or dialect.name
    modes, errors = {}, []
    for uid in entities:
        node = nodes[uid]
        resolved = dc.resolve_enforcement(node, caps, strict=strict)
        modes[uid] = dict(_g(resolved, "modes") or {})
        msgs = list(_g(resolved, "errors") or [])
        msgs.extend(
            dialect.validate_physical((_g(node, "physical") or {}).get(phys_key) or {})
        )
        errors.extend(f"{uid}: {m}" for m in msgs)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002: compute changes
    cs = de.diff(manifest, catalog, dialect, modes, previous=previous,
                 repo_root=repo_root)
    dialect.bind(manifest)
    changes = [_norm(ch) for ch in _g(cs, "changes") or []]
    diff_warnings = list(_g(cs, "warnings") or [])
    unmanaged = list(_g(cs, "unmanaged") or [])
    planner_warnings = []

    # R-PLAN-006: selection
    if select is not None:
        selected = set(select)
        skipped = any(c["kind"] == "drop_table" for c in changes)
        changes = [
            c for c in changes
            if c["kind"] != "drop_table" and c["unique_id"] in selected
        ]
        if skipped:
            planner_warnings.append("drop_table changes are skipped when selecting")

    cat_nodes = _g(catalog, "nodes") or {}
    cat_by_key = {}
    for n in cat_nodes.values():
        cat_by_key.setdefault(mt.relation_key(n).lower(), n)
    renamed = {
        c["unique_id"]: _g(c["detail"], "from")
        for c in changes if c["kind"] == "rename_table"
    }

    def catalog_node(uid, rk):
        found = cat_by_key.get(rk.lower())
        if found is None and uid in renamed:
            found = cat_by_key.get(f"{rk.rsplit('.', 1)[0]}.{renamed[uid]}".lower())
        return found

    pos = {uid: i for i, uid in enumerate(dg.deploy_order(manifest))}

    def order(uid):
        return (pos.get(uid, len(pos)), uid)

    def column(c):
        return _named(_g(nodes[c["unique_id"]], "columns"), c["column"])

    def grant_of(c):
        return mt.Grant(privilege=_g(c["detail"], "privilege"),
                        to=[_g(c["detail"], "role")])

    renderers = {
        "rename_table": lambda c, n, cat: dialect.rename_table(
            cat, _g(c["detail"], "to")),
        "rename_column": lambda c, n, cat: dialect.rename_column(
            n, _g(c["detail"], "from"), _g(c["detail"], "to")),
        "add_column": lambda c, n, cat: dialect.add_column(n, column(c)),
        "drop_column": lambda c, n, cat: dialect.drop_column(n, c["column"]),
        "alter_column_type": lambda c, n, cat: dialect.alter_column_type(
            n, column(c), old=_old_column(cat, column(c), c["column"])),
        "alter_column_nullable": lambda c, n, cat: dialect.alter_column_nullable(
            n, column(c)),
        "alter_column_default": lambda c, n, cat: dialect.alter_column_default(
            n, column(c)),
        "alter_table_comment": lambda c, n, cat: dialect.comment_table(n),
        "alter_column_comment": lambda c, n, cat: dialect.comment_column(
            n, column(c)),
        "add_constraint": lambda c, n, cat: dialect.add_constraint(
            n, c["constraint_kind"],
            _constraint(dialect, n, c["constraint_kind"], c["constraint"]),
            _g(c["detail"], "mode")),
        "drop_constraint": lambda c, n, cat: dialect.drop_constraint(
            cat, c["constraint_kind"], _g(c["detail"], "name")),
        "add_index": lambda c, n, cat: dialect.create_index(
            n, _named(_g(n, "indexes"), c["constraint"])),
        "drop_index": lambda c, n, cat: dialect.drop_index(
            n, _g(c["detail"], "name")),
        "grant": lambda c, n, cat: dialect.grant(n, grant_of(c)),
        "revoke": lambda c, n, cat: dialect.revoke(n, grant_of(c)),
    }

    created = [c for c in changes if c["kind"] == "create_table"]
    dropped = [c for c in changes if c["kind"] == "drop_table"]
    existing = [c for c in changes if c["kind"] not in ("create_table", "drop_table")]

    # R-PLAN-005: render existing-table changes, falling back to a rebuild
    rendered, rebuild = {}, {}
    for c in existing:
        uid = c["unique_id"]
        if c["kind"] == "rebuild_table":
            rebuild.setdefault(uid, c)
        elif uid not in rebuild:
            try:
                rendered[id(c)] = list(renderers[c["kind"]](
                    c, nodes[uid], catalog_node(uid, c["relation_key"])))
            except unsupported:
                rk = c["relation_key"]
                reason = f"{c['kind']} not supported on {dname}"
                rebuild[uid] = {
                    "kind": "rebuild_table", "unique_id": uid, "relation_key": rk,
                    "classification": "destructive", "column": None,
                    "constraint": None, "constraint_kind": None,
                    "detail": {"reason": reason},
                    "message": f"rebuild {rk}: {reason}",
                }
                planner_warnings.append(f"rebuilding {rk}: {reason}")
    kept = [c for c in existing if c["unique_id"] not in rebuild]
    planned = created + dropped + kept + list(rebuild.values())

    rebuild_uids = sorted(rebuild, key=order)
    rebuild_sql, failures = {}, []
    for uid in rebuild_uids:
        c = rebuild[uid]
        cat = catalog_node(uid, c["relation_key"])
        try:
            fk_drops = [
                (_g(fk, "name"),
                 dialect.drop_constraint(cat, "foreign_key", _g(fk, "name")))
                for fk in _g(cat, "foreign_keys") or []
            ]
            rebuild_sql[uid] = (fk_drops,
                                dialect.rebuild_table(cat, nodes[uid], modes[uid]))
        except unsupported as e:
            failures.append(f"{c['relation_key']}: cannot rebuild on {dname}: {e}")
    if failures:
        raise PlanError(failures)

    # R-PLAN-004: foreign keys closing a cycle
    created_uids = {c["unique_id"] for c in created}
    cyclic_children = {
        uid for uid in map(_fk_child, dg.cyclic_foreign_keys(manifest))
        if uid in created_uids
    }
    created_sorted = sorted(created, key=lambda c: order(c["unique_id"]))
    deferred, cycle_errors = [], []
    for c in created_sorted:
        uid = c["unique_id"]
        if uid in cyclic_children:
            for fk in _g(nodes[uid], "foreign_keys") or []:
                name = _g(fk, "name")
                mode = modes[uid].get(name)
                if mode in _DECLARED:
                    try:
                        deferred.append((c, name, dialect.add_constraint(
                            nodes[uid], "foreign_key", fk, mode)))
                    except unsupported:
                        cycle_errors.append(
                            f"{name}: foreign key cycle cannot be declared on "
                            f"{dname}; set enforcement: test")
    if cycle_errors:
        raise PlanError(cycle_errors)

    # R-PLAN-010: indexes blocking alterations
    blocked = {}
    if _g(caps, "index_blocks_alter"):
        for c in kept:
            if c["kind"] in _BLOCKING:
                blocked.setdefault(c["unique_id"], c["relation_key"])

    steps = []

    def emit(phase, kind, classification, uid, rk, description, statements):
        for sql in statements:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=phase, kind=kind,
                classification=classification, unique_id=uid, relation_key=rk,
                sql=sql, description=description))

    def emit_change(phase, c, statements):
        emit(phase, c["kind"], c["classification"], c["unique_id"],
             c["relation_key"], c["message"], statements)

    def emit_kept(phase, predicate):
        for c in kept:
            if predicate(c):
                emit_change(phase, c, rendered[id(c)])

    # create_schema
    schemas = sorted({
        (_g(nodes[c["unique_id"]], "database") or "",
         _g(nodes[c["unique_id"]], "schema"))
        for c in created
    })
    for db, schema in schemas:
        key = f"{db}.{schema}" if db else schema
        emit("create_schema", "create_schema", "additive", None, key,
             f"create schema {key}", dialect.create_schema(schema, db or None))

    # drop_constraint
    emit_kept("drop_constraint", lambda c: c["kind"] == "drop_constraint"
              and c["constraint_kind"] == "foreign_key")
    for c in dropped:
        cat = cat_nodes.get(c["unique_id"])
        rk = c["relation_key"]
        for fk in _g(cat, "foreign_keys") or []:
            name = _g(fk, "name")
            emit("drop_constraint", "drop_constraint", "safe", c["unique_id"], rk,
                 f"drop foreign key {name} on {rk}",
                 dialect.drop_constraint(cat, "foreign_key", name))
    for uid in rebuild_uids:
        rk = rebuild[uid]["relation_key"]
        for name, statements in rebuild_sql[uid][0]:
            emit("drop_constraint", "drop_constraint", "safe", uid, rk,
                 f"drop foreign key {name} on {rk}", statements)
    emit_kept("drop_constraint", lambda c: c["kind"] == "drop_constraint"
              and c["constraint_kind"] != "foreign_key")
    for uid, rk in blocked.items():
        cat = catalog_node(uid, rk)
        for idx in _g(cat, "indexes") or []:
            name = _g(idx, "name")
            emit("drop_constraint", "drop_index", "safe", uid, rk,
                 f"drop index {name} on {rk}", dialect.drop_index(cat, name))

    # rename
    emit_kept("rename", lambda c: c["kind"] == "rename_table")
    emit_kept("rename", lambda c: c["kind"] == "rename_column")

    # create_table
    for c in created_sorted:
        uid = c["unique_id"]
        emit_change("create_table", c, dialect.create_table(
            nodes[uid], modes[uid], foreign_keys=uid not in cyclic_children))

    # alter_column
    alters = sorted(
        (c for c in kept if c["kind"] in _ALTER_COLUMN),
        key=lambda c: order(c["unique_id"]) + (c["kind"] != "add_column",))
    for c in alters:
        emit_change("alter_column", c, rendered[id(c)])

    # rebuild
    for uid in rebuild_uids:
        emit_change("rebuild", rebuild[uid], rebuild_sql[uid][1])

    # add_constraint
    emit_kept("add_constraint", lambda c: c["kind"] == "add_constraint"
              and c["constraint_kind"] != "foreign_key")
    emit_kept("add_constraint", lambda c: c["kind"] == "add_constraint"
              and c["constraint_kind"] == "foreign_key")
    for c, name, statements in deferred:
        rk = c["relation_key"]
        emit("add_constraint", "add_constraint", "additive", c["unique_id"], rk,
             f"add foreign key {name} to {rk}", statements)

    # index
    emit_kept("index", lambda c: c["kind"] == "add_index"
              and c["unique_id"] not in blocked)
    for uid, rk in blocked.items():
        for idx in _g(nodes[uid], "indexes") or []:
            emit("index", "add_index", "safe", uid, rk,
                 f"create index {_g(idx, 'name')} on {rk}",
                 dialect.create_index(nodes[uid], idx))

    # metadata
    emit_kept("metadata", lambda c: c["kind"] in _COMMENTS)
    emit_kept("metadata", lambda c: c["kind"] == "grant")
    emit_kept("metadata", lambda c: c["kind"] == "revoke")

    # drop
    emit_kept("drop", lambda c: c["kind"] == "drop_index"
              and c["unique_id"] not in blocked)
    emit_kept("drop", lambda c: c["kind"] == "drop_column")
    for c in dropped:
        emit_change("drop", c, dialect.drop_table(cat_nodes.get(c["unique_id"])))

    # R-PLAN-007
    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for c in planned:
        summary[c["classification"]] += 1
    enforcement = {
        uid: modes[uid] for uid in entities if select is None or uid in selected
    }
    return Plan(
        metadata=dict(mt.new_metadata()),
        project_name=_g(manifest, "project_name"),
        target_name=_g(manifest, "target_name"),
        adapter_type=_g(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=summary["destructive"] > 0,
        enforcement=enforcement,
        warnings=diff_warnings + planner_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------- artifacts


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
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    version = (data.get("metadata") or {}).get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise PlanError([
            f"{path}: unsupported dmt_schema_version {version!r} "
            f"(expected {_SCHEMA_VERSION})"])
    kwargs = {f.name: data.get(f.name) for f in dataclasses.fields(Plan)}
    kwargs["steps"] = [PlanStep(**s) for s in data.get("steps") or []]
    return Plan(**kwargs)


def render_sql(p):
    s = p.summary
    header = (
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
        f"-- {s['additive']} additive, {s['safe']} safe, "
        f"{s['destructive']} destructive"
    )
    blocks = [
        f"-- [{st.index}] {st.classification}: {st.description}\n{st.sql};"
        for st in p.steps
    ]
    body = "\n\n".join(blocks) if blocks else "-- no changes"
    return header + "\n\n" + body + "\n"
