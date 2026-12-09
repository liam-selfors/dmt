"""Migration planner: turns a manifest/catalog diff into an ordered,
dialect-rendered deployment plan."""

import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(name, slug, repo_root):
    base = None
    if repo_root:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(
            getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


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
    unique_id: object
    relation_key: object
    sql: str
    description: str
    reasons: list = field(default_factory=list)


@dataclass
class Plan:
    metadata: dict
    project_name: object
    target_name: object
    adapter_type: object
    steps: list
    summary: dict
    has_destructive: bool
    enforcement: dict
    warnings: list
    unmanaged: list


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BLOCKING_KINDS = ("rename_table", "rename_column", "drop_column",
                   "alter_column_type", "alter_column_nullable")
_ALTER_KINDS = ("add_column", "alter_column_type", "alter_column_nullable",
                "alter_column_default")
_METADATA_KINDS = ("alter_table_comment", "alter_column_comment", "grant",
                   "revoke")
_INDEX_KINDS = ("add_index", "drop_index")


def _find(items, *names):
    wanted = {x.lower() for x in names if x}
    return next((i for i in items if _get(i, "name").lower() in wanted), None)


def _reason(c):
    return {"kind": _get(c, "kind"), "column": _get(c, "column"),
            "constraint": _get(c, "constraint"),
            "constraint_kind": _get(c, "constraint_kind"),
            "detail": dict(_get(c, "detail")),
            "message": _get(c, "message")}


# ---------------------------------------------------------------------------
# plan
# ---------------------------------------------------------------------------

def plan(manifest, catalog, dialect, *, previous=None, select=None,
         strict=False, repo_root=None):
    dc = _load("dialect_core", "dialect-core", repo_root)
    de = _load("diff_engine", "diff-engine", repo_root)
    dg = _load("dependency_graph", "dependency-graph", repo_root)
    mt = _load("manifest_types", "manifest-types", repo_root)
    unsupported = dc.UnsupportedOperation

    dialect.bind(manifest)
    caps = _get(dialect, "capabilities")
    dname = _get(caps, "dialect")
    nodes = _get(manifest, "nodes")
    strict_eff = bool(strict or _get(manifest, "defaults").get(
        "strict_constraints", False))
    phys_key = _get(dialect, "variant") or _get(dialect, "name")

    # R-PLAN-001
    modes = {}
    errors = []
    for uid, node in nodes.items():
        if _get(node, "resource_type") != "entity":
            continue
        res = dc.resolve_enforcement(node, caps, strict=strict_eff)
        modes[uid] = dict(_get(res, "modes"))
        msgs = list(_get(res, "errors"))
        msgs += list(dialect.validate_physical(
            _get(node, "physical").get(phys_key, {})))
        errors.extend(f"{uid}: {m}" for m in msgs)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002
    cs = de.diff(manifest, catalog, dialect, modes, previous=previous,
                 repo_root=repo_root)
    dialect.bind(manifest)
    changes = list(_get(cs, "changes"))
    warnings = []

    # R-PLAN-006
    if select is not None:
        sel = set(select)
        dropped = [c for c in changes if _get(c, "kind") == "drop_table"]
        changes = [c for c in changes if _get(c, "kind") != "drop_table"
                   and _get(c, "unique_id") in sel]
        if dropped:
            warnings.append("drop_table changes are skipped when selecting")

    cat_nodes = _get(catalog, "nodes")
    cat_by_key = {mt.relation_key(cn).lower(): cn for cn in cat_nodes.values()}

    def catalog_node(n):
        hit = cat_by_key.get(mt.relation_key(n).lower())
        if hit is None and _get(n, "renamed_from"):
            old = dataclasses.replace(n, name=_get(n, "renamed_from"))
            hit = cat_by_key.get(mt.relation_key(old).lower())
        return hit

    def constraint_info(c, n):
        ck = _get(c, "constraint_kind")
        name = _get(c, "constraint")
        if ck == "primary_key":
            k = _get(n, "primary_key")
        else:
            pool = {
                "unique": lambda: list(_get(n, "unique_keys")),
                "foreign_key": lambda: list(_get(n, "foreign_keys")),
                "check": lambda: list(_get(n, "checks"))
                + list(dialect.accepted_value_checks(n)),
            }[ck]()
            k = next(x for x in pool if _get(x, "name") == name)
        return ck, k, modes[_get(c, "unique_id")][name]

    def render(c, n, cn):
        k = _get(c, "kind")
        d = _get(c, "detail")
        if k == "rename_table":
            return dialect.rename_table(cn, d["to"])
        if k == "rename_column":
            return dialect.rename_column(n, d["from"], d["to"])
        if k in ("add_column", "alter_column_nullable", "alter_column_default",
                 "alter_column_comment"):
            col = _find(_get(n, "columns"), _get(c, "column"))
            method = {"add_column": dialect.add_column,
                      "alter_column_nullable": dialect.alter_column_nullable,
                      "alter_column_default": dialect.alter_column_default,
                      "alter_column_comment": dialect.comment_column}[k]
            return method(n, col)
        if k == "alter_column_type":
            col = _find(_get(n, "columns"), _get(c, "column"))
            old = _find(_get(cn, "columns"), _get(col, "name"),
                        _get(col, "renamed_from"))
            return dialect.alter_column_type(n, col, old=old)
        if k == "alter_table_comment":
            return dialect.comment_table(n)
        if k in ("grant", "revoke"):
            g = mt.Grant(privilege=d["privilege"], to=[d["role"]])
            return getattr(dialect, k)(n, g)
        if k == "add_constraint":
            ck, con, mode = constraint_info(c, n)
            return dialect.add_constraint(n, ck, con, mode)
        if k == "drop_constraint":
            return dialect.drop_constraint(cn, _get(c, "constraint_kind"),
                                           d["name"])
        if k == "add_index":
            idx = next(i for i in _get(n, "indexes")
                       if _get(i, "name") == _get(c, "constraint"))
            return dialect.create_index(n, idx)
        if k == "drop_index":
            return dialect.drop_index(n, d["name"])
        if k == "drop_column":
            return dialect.drop_column(n, _get(c, "column"))
        return dialect.rebuild_table(cn, n, modes[_get(c, "unique_id")])

    # Group existing-table changes
    created = [_get(c, "unique_id") for c in changes
               if _get(c, "kind") == "create_table"]
    created_set = set(created)
    table_changes = {}
    for c in changes:
        if _get(c, "kind") in ("create_table", "drop_table"):
            continue
        table_changes.setdefault(_get(c, "unique_id"), []).append(c)

    index_blocks = bool(_get(caps, "index_blocks_alter"))
    rendered = {}
    rebuild_info = {}
    replaced = {}
    blocked = []
    rebuild_errors = []
    for uid, tch in table_changes.items():
        n = nodes[uid]
        cn = catalog_node(n)
        is_blocked = index_blocks and any(
            _get(c, "kind") in _BLOCKING_KINDS for c in tch)
        failure = None
        for c in tch:
            if is_blocked and _get(c, "kind") in _INDEX_KINDS:
                continue
            try:
                rendered[id(c)] = list(render(c, n, cn))
            except unsupported:
                failure = _get(c, "kind")
                break
        rk = _get(tch[0], "relation_key")
        rebuild_change = None
        if failure is not None:
            reason = f"{failure} not supported on {dname}"
            msg = (f"rebuild {rk}: {reason} ("
                   + "; ".join(_get(c, "message") for c in tch) + ")")
            rebuild_change = {
                "kind": "rebuild_table", "unique_id": uid, "relation_key": rk,
                "classification": "destructive", "column": None,
                "constraint": None, "constraint_kind": None,
                "detail": {"reason": reason}, "message": msg}
            reasons = [_reason(c) for c in tch]
            replaced[uid] = rebuild_change
            warnings.append(f"rebuilding {rk}: {reason}")
        else:
            rebuild_change = next((c for c in tch
                                   if _get(c, "kind") == "rebuild_table"), None)
            reasons = [_reason(rebuild_change)] if rebuild_change else []
        if rebuild_change is not None:
            try:
                fk_drops = [(_get(fk, "name"), list(dialect.drop_constraint(
                    cn, "foreign_key", _get(fk, "name"))))
                    for fk in _get(cn, "foreign_keys")]
                sqls = list(dialect.rebuild_table(cn, n, modes[uid]))
            except unsupported as e:
                rebuild_errors.append(f"{rk}: cannot rebuild on {dname}: {e}")
                continue
            rebuild_info[uid] = {"reasons": reasons, "sqls": sqls,
                                 "fk": fk_drops, "cn": cn}
        elif is_blocked:
            blocked.append(uid)
    if rebuild_errors:
        raise PlanError(rebuild_errors)
    blocked_set = set(blocked)

    # Planned changes (planner rebuilds replace their table's changes)
    planned = []
    for c in changes:
        uid = _get(c, "unique_id")
        if uid in replaced and _get(c, "kind") not in ("create_table",
                                                       "drop_table"):
            if replaced[uid] is not None:
                planned.append(replaced[uid])
                replaced[uid] = None
            continue
        planned.append(c)

    steps = []

    def emit(phase, c, sqls, reasons=None):
        rs = [_reason(c)] if reasons is None else reasons
        for s in sqls:
            steps.append({
                "phase": phase, "kind": _get(c, "kind"),
                "classification": _get(c, "classification"),
                "unique_id": _get(c, "unique_id"),
                "relation_key": _get(c, "relation_key"), "sql": s,
                "description": _get(c, "message"), "reasons": list(rs)})

    def emit_own(phase, kind, classification, uid, rk, description, sqls):
        for s in sqls:
            steps.append({
                "phase": phase, "kind": kind, "classification": classification,
                "unique_id": uid, "relation_key": rk, "sql": s,
                "description": description, "reasons": []})

    def of_kind(*kinds):
        return [c for c in planned if _get(c, "kind") in kinds]

    # create_schema
    pairs = sorted({(_get(nodes[u], "database") or "", _get(nodes[u], "schema"))
                    for u in created})
    for db, schema in pairs:
        key = f"{db}.{schema}" if db else schema
        emit_own("create_schema", "create_schema", "additive", None, key,
                 f"create schema {key}", dialect.create_schema(schema, db or None))

    # drop_constraint
    drops = of_kind("drop_constraint")
    for c in drops:
        if _get(c, "constraint_kind") == "foreign_key":
            emit("drop_constraint", c, rendered[id(c)])
    for c in planned:
        kind = _get(c, "kind")
        uid = _get(c, "unique_id")
        if kind == "drop_table":
            cn = cat_nodes[uid]
            fk_drops = [(_get(fk, "name"), dialect.drop_constraint(
                cn, "foreign_key", _get(fk, "name")))
                for fk in _get(cn, "foreign_keys")]
        elif kind == "rebuild_table":
            cn = rebuild_info[uid]["cn"]
            fk_drops = rebuild_info[uid]["fk"]
        else:
            continue
        crk = mt.relation_key(cn)
        for name, sqls in fk_drops:
            emit_own("drop_constraint", "drop_constraint", "safe", uid, crk,
                     f"drop foreign key {name} on {crk}", sqls)
    for c in drops:
        if _get(c, "constraint_kind") != "foreign_key":
            emit("drop_constraint", c, rendered[id(c)])
    for uid in blocked:
        cn = catalog_node(nodes[uid])
        crk = mt.relation_key(cn)
        for idx in _get(cn, "indexes"):
            name = _get(idx, "name")
            emit_own("drop_constraint", "drop_index", "safe", uid, crk,
                     f"drop index {name} on {crk}",
                     dialect.drop_index(cn, name))

    # rename
    for c in of_kind("rename_table") + of_kind("rename_column"):
        emit("rename", c, rendered[id(c)])

    # create_table
    order = list(dg.deploy_order(manifest))
    rank = {u: i for i, u in enumerate(order)}
    cyclic_children = set()
    for item in dg.cyclic_foreign_keys(manifest):
        child = item[0] if isinstance(item, (tuple, list)) else _get(
            item, "unique_id")
        if child in created_set:
            cyclic_children.add(child)
    create_changes = {_get(c, "unique_id"): c for c in of_kind("create_table")}
    created_ordered = [u for u in order if u in create_changes]
    for uid in created_ordered:
        emit("create_table", create_changes[uid], dialect.create_table(
            nodes[uid], modes[uid],
            foreign_keys=uid not in cyclic_children))

    # alter_column
    alters = sorted(of_kind(*_ALTER_KINDS),
                    key=lambda c: rank.get(_get(c, "unique_id"), len(rank)))
    for c in alters:
        emit("alter_column", c, rendered[id(c)])

    # rebuild
    for c in of_kind("rebuild_table"):
        info = rebuild_info[_get(c, "unique_id")]
        emit("rebuild", c, info["sqls"], info["reasons"])

    # add_constraint
    adds = of_kind("add_constraint")
    groups = [[c for c in adds if _get(c, "constraint_kind") in
               ("primary_key", "unique")],
              [c for c in adds if _get(c, "constraint_kind") == "check"],
              [c for c in adds if _get(c, "constraint_kind") == "foreign_key"]]
    for group in groups:
        for c in group:
            emit("add_constraint", c, rendered[id(c)])
            uid = _get(c, "unique_id")
            if uid not in created_set and uid not in rebuild_info:
                n = nodes[uid]
                ck, con, mode = constraint_info(c, n)
                message = dialect.add_constraint_warning(n, ck, con, mode)
                if message:
                    warnings.append(message)
    for uid in created_ordered:
        if uid not in cyclic_children:
            continue
        n = nodes[uid]
        for fk in _get(n, "foreign_keys"):
            name = _get(fk, "name")
            mode = modes[uid][name]
            if mode not in ("native", "informational"):
                continue
            try:
                sqls = dialect.add_constraint(n, "foreign_key", fk, mode)
            except unsupported:
                raise PlanError([
                    f"{name}: foreign key cycle cannot be declared on "
                    f"{dname}; set enforcement: test"])
            emit("add_constraint", create_changes[uid], sqls)

    # index
    for c in of_kind("add_index"):
        if _get(c, "unique_id") not in blocked_set:
            emit("index", c, rendered[id(c)])
    for uid in blocked:
        n = nodes[uid]
        nrk = mt.relation_key(n)
        for idx in _get(n, "indexes"):
            emit_own("index", "add_index", "safe", uid, nrk,
                     f"create index {_get(idx, 'name')} on {nrk}",
                     dialect.create_index(n, idx))

    # metadata
    for c in of_kind(*_METADATA_KINDS):
        emit("metadata", c, rendered[id(c)])

    # drop
    for c in of_kind("drop_index"):
        if _get(c, "unique_id") not in blocked_set:
            emit("drop", c, rendered[id(c)])
    for c in of_kind("drop_column"):
        emit("drop", c, rendered[id(c)])
    for c in of_kind("drop_table"):
        emit("drop", c, dialect.drop_table(cat_nodes[_get(c, "unique_id")]))

    # R-PLAN-007
    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for c in planned:
        summary[_get(c, "classification")] += 1
    enforcement = {uid: m for uid, m in modes.items()
                   if select is None or uid in set(select)}

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_get(manifest, "project_name"),
        target_name=_get(manifest, "target_name"),
        adapter_type=_get(manifest, "adapter_type"),
        steps=[PlanStep(index=i, **s) for i, s in enumerate(steps, 1)],
        summary=summary,
        has_destructive=summary["destructive"] > 0,
        enforcement=enforcement,
        warnings=list(_get(cs, "warnings")) + warnings,
        unmanaged=list(_get(cs, "unmanaged")),
    )


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------

def plan_to_dict(p):
    return dataclasses.asdict(p)


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w",
              encoding="utf-8") as f:
        f.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w",
              encoding="utf-8") as f:
        f.write(render_sql(p))


def read_plan(path):
    if not os.path.isfile(path):
        raise PlanError([f"plan file not found: {path}"])
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    version = d["metadata"].get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
    steps = [PlanStep(index=s["index"], phase=s["phase"], kind=s["kind"],
                      classification=s["classification"],
                      unique_id=s["unique_id"],
                      relation_key=s["relation_key"], sql=s["sql"],
                      description=s["description"],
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
    header = (f"-- dmt plan for {p.project_name} on {p.target_name} "
              f"({p.adapter_type})\n"
              f"-- {s['additive']} additive, {s['safe']} safe, "
              f"{s['destructive']} destructive")

    def key(st):
        return (st.description, st.kind, st.classification, st.unique_id)

    runs = []
    for st in p.steps:
        if runs and key(runs[-1][-1]) == key(st):
            runs[-1].append(st)
        else:
            runs.append([st])
    blocks = []
    for run in runs:
        first, last = run[0], run[-1]
        label = (f"[{first.index}]" if len(run) == 1
                 else f"[{first.index}-{last.index}]")
        lines = [f"-- {label} {first.classification}: {first.description}"]
        lines += [f"{st.sql};" for st in run]
        blocks.append("\n".join(lines))
    body = "\n\n".join(blocks) if blocks else "-- no changes"
    return header + "\n\n" + body + "\n"
