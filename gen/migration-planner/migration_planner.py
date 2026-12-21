"""Migration planner: turns the differences between a manifest and a
target's catalog into an ordered, dialect-rendered deployment plan."""

import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List

DMT_SCHEMA_VERSION = 1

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
    "validate",
]
CS, DC, RN, CT, AC, RB, AD, IX, MD, DR, VA = range(len(PHASES))

_HERE = os.path.dirname(os.path.abspath(__file__))

_CHANGE_FIELDS = ("kind", "column", "constraint", "constraint_kind", "detail", "message")
_BLOCKING = ("rename_table", "rename_column", "drop_column",
             "alter_column_type", "alter_column_nullable")
_DECLARED = ("native", "informational")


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
    sql: str = None
    description: str = None
    reasons: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class Plan:
    metadata: Dict[str, Any] = field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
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
    unique_id: str
    description: str
    steps: list


# --------------------------------------------------------------------------
# dependency loading


def _tool_root():
    d = _HERE
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not (base and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    kwargs = {}
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        kwargs = {"submodule_search_locations": [os.path.dirname(path)]}
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(modname, path, **kwargs)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# --------------------------------------------------------------------------
# helpers


def _change_dict(c):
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


def _reason(c):
    return {k: copy.deepcopy(c[k]) for k in _CHANGE_FIELDS}


def _obj_name(c):
    return c["detail"].get("name") or c["constraint"]


def _column(node, name):
    return next((col for col in node.columns if col.name.lower() == name.lower()), None)


def _constraint(dialect, node, kind, name):
    if kind == "primary_key":
        return node.primary_key
    if kind == "unique":
        items = list(node.unique_keys)
    elif kind == "foreign_key":
        items = list(node.foreign_keys)
    else:
        items = list(node.checks) + list(dialect.accepted_value_checks(node))
    return next((k for k in items if _g(k, "name") == name), None)


def _cyclic_child(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _g(item, "child") or _g(item, "unique_id")


def _entry(key, phase, kind, classification, uid, rk, description, reasons, sqls):
    return {
        "key": key,
        "phase": PHASES[phase],
        "kind": kind,
        "classification": classification,
        "unique_id": uid,
        "relation_key": rk,
        "description": description,
        "reasons": reasons,
        "sqls": list(sqls),
        "warn": None,
        "vname": None,
    }


def _from_change(key, phase, c, sqls):
    return _entry(key, phase, c["kind"], c["classification"], c["unique_id"],
                  c["relation_key"], c["message"], [_reason(c)], sqls)


def _summary(groups):
    counts = {"additive": 0, "safe": 0, "destructive": 0}
    for g in groups:
        counts[g.classification] += 1
    return counts


# --------------------------------------------------------------------------
# plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _load("dialect-core", "dialect_core", repo_root)
    dg = _load("dependency-graph", "dependency_graph", repo_root)
    de = _load("diff-engine", "diff_engine", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    unsupported = dc.UnsupportedOperation

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = caps.dialect

    # R-PLAN-001: enforcement and physical validation
    eff_strict = bool(strict or manifest.defaults.get("strict_constraints", False))
    entities = sorted(uid for uid, n in manifest.nodes.items() if n.resource_type == "entity")
    phys_key = dialect.variant or dialect.name
    modes = {}
    errors = []
    for uid in entities:
        node = manifest.nodes[uid]
        res = dc.resolve_enforcement(node, caps, strict=eff_strict)
        modes[uid] = dict(_g(res, "modes"))
        msgs = list(_g(res, "errors")) + list(dialect.validate_physical(node.physical.get(phys_key, {})))
        errors.extend(f"{uid}: {m}" for m in msgs)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002: diff
    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except unsupported as e:
        raise PlanError([str(e)])
    dialect.bind(manifest)
    changes = [_change_dict(c) for c in _g(cs, "changes")]

    planner_warnings = []

    # R-PLAN-006: selection
    selected = set(select) if select is not None else set(entities)
    if select is not None:
        if any(c["kind"] == "drop_table" for c in changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in selected]
    for i, c in enumerate(changes):
        c["idx"] = i

    # R-PLAN-013: deferred validation
    validation = manifest.defaults.get("constraint_validation", "immediate")
    use_not_valid = validation == "deferred" and caps.not_valid
    if validation == "deferred" and not caps.not_valid:
        planner_warnings.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            "constraints are checked when they are added")

    order = {uid: i for i, uid in enumerate(dg.deploy_order(manifest))}

    def dep(uid):
        return order.get(uid, len(order))

    cyclic_children = {_cyclic_child(x) for x in dg.cyclic_foreign_keys(manifest)}

    tables = {}
    for c in changes:
        tables.setdefault(c["unique_id"], []).append(c)
    created = {c["unique_id"] for c in changes if c["kind"] == "create_table"}
    dropped = {c["unique_id"] for c in changes if c["kind"] == "drop_table"}
    diff_rebuilt = {c["unique_id"] for c in changes if c["kind"] == "rebuild_table"}
    not_plain = created | diff_rebuilt

    table_renames = {c["unique_id"]: c["detail"] for c in changes if c["kind"] == "rename_table"}
    col_renames = {(c["unique_id"], c["detail"]["to"]): c["detail"]["from"]
                   for c in changes if c["kind"] == "rename_column"}

    cat_by_key = {mt.relation_key(n).lower(): n for n in catalog.nodes.values()}

    def cat_node(uid):
        d = manifest.nodes[uid]
        probe = dataclasses.replace(d, name=table_renames.get(uid, {}).get("from", d.name))
        return cat_by_key.get(mt.relation_key(probe).lower())

    r010 = {uid for uid, tcs in tables.items()
            if caps.index_blocks_alter and uid not in diff_rebuilt
            and any(c["kind"] in _BLOCKING for c in tcs)}

    def schema_of(uid):
        return (manifest.nodes[uid].schema or "").lower()

    added_indexes = {(schema_of(c["unique_id"]), _obj_name(c).lower())
                     for c in changes if c["kind"] == "add_index" and c["unique_id"] not in r010}

    def fk_drops(cnode, idx, uid):
        rk = mt.relation_key(cnode)
        return [
            _entry((DC, 1, idx, j), DC, "drop_constraint", "safe", uid, rk,
                   f"drop foreign_key {fk.name} on {rk}", [],
                   dialect.drop_constraint(cnode, "foreign_key", fk.name))
            for j, fk in enumerate(cnode.foreign_keys)
        ]

    state = {"kind": None}

    def render_table(uid, tcs):
        desired = manifest.nodes.get(uid)
        plain = uid not in not_plain
        out = []
        for c in tcs:
            k = c["kind"]
            i = c["idx"]
            state["kind"] = k
            if uid in r010 and k in ("add_index", "drop_index"):
                continue
            if uid in created and k in ("add_index", "alter_table_comment", "alter_column_comment"):
                continue
            if k == "create_table":
                out.append(_from_change((CT, 0, dep(uid), i), CT, c, dialect.create_table(
                    desired, modes[uid], foreign_keys=uid not in cyclic_children)))
            elif k == "drop_table":
                cn = catalog.nodes[uid]
                out.extend(fk_drops(cn, i, uid))
                out.append(_from_change((DR, 2, i, 0), DR, c, dialect.drop_table(cn)))
            elif k == "rename_table":
                out.append(_from_change((RN, 0, i, 0), RN, c,
                                        dialect.rename_table(cat_node(uid), c["detail"]["to"])))
            elif k == "rename_column":
                out.append(_from_change((RN, 1, i, 0), RN, c, dialect.rename_column(
                    desired, c["detail"]["from"], c["detail"]["to"])))
            elif k == "add_column":
                out.append(_from_change((AC, 0, dep(uid), i), AC, c,
                                        dialect.add_column(desired, _column(desired, c["column"]))))
            elif k == "alter_column_type":
                old_col = _column(cat_node(uid), col_renames.get((uid, c["column"]), c["column"]))
                out.append(_from_change((AC, 0, dep(uid), i), AC, c, dialect.alter_column_type(
                    desired, _column(desired, c["column"]), old=old_col)))
            elif k == "alter_column_nullable":
                out.append(_from_change((AC, 0, dep(uid), i), AC, c, dialect.alter_column_nullable(
                    desired, _column(desired, c["column"]))))
            elif k == "alter_column_default":
                out.append(_from_change((AC, 0, dep(uid), i), AC, c, dialect.alter_column_default(
                    desired, _column(desired, c["column"]))))
            elif k == "drop_column":
                out.append(_from_change((DR, 1, i, 0), DR, c, dialect.drop_column(desired, c["column"])))
            elif k == "drop_constraint":
                sub = 0 if c["constraint_kind"] == "foreign_key" else 2
                out.append(_from_change((DC, sub, i, 0), DC, c, dialect.drop_constraint(
                    cat_node(uid), c["constraint_kind"], _obj_name(c))))
            elif k == "add_constraint":
                ck = c["constraint_kind"]
                name = c["constraint"]
                kobj = _constraint(dialect, desired, ck, name)
                mode = modes[uid][name]
                nv = use_not_valid and plain and ck in ("check", "foreign_key") and mode == "native"
                if nv:
                    sqls = dialect.add_constraint(desired, ck, kobj, mode, not_valid=True)
                else:
                    sqls = dialect.add_constraint(desired, ck, kobj, mode)
                sub = {"primary_key": 0, "unique": 0, "check": 1}.get(ck, 2)
                e = _from_change((AD, sub, i, 0), AD, c, sqls)
                e["warn"] = (desired, ck, kobj, mode) if plain else None
                out.append(e)
                if nv:
                    v = _entry(None, VA, "validate_constraint", "safe", uid, c["relation_key"],
                               f"validate {ck} {name} on {c['relation_key']}", [],
                               dialect.validate_constraint(desired, ck, name))
                    v["vname"] = name
                    out.append(v)
            elif k == "validate_constraint":
                name = _obj_name(c)
                v = _from_change(None, VA, c, dialect.validate_constraint(
                    desired, c["constraint_kind"], name))
                v["vname"] = name
                out.append(v)
            elif k == "add_index":
                ix = next(x for x in desired.indexes if x.name == _obj_name(c))
                out.append(_from_change((IX, 0, i, 0), IX, c, dialect.create_index(desired, ix)))
            elif k == "drop_index":
                name = _obj_name(c)
                if (schema_of(uid), name.lower()) in added_indexes:
                    out.append(_from_change((DC, 4, i, 0), DC, c, dialect.drop_index(cat_node(uid), name)))
                else:
                    out.append(_from_change((DR, 0, i, 0), DR, c, dialect.drop_index(desired, name)))
            elif k == "alter_table_comment":
                out.append(_from_change((MD, 0, i, 0), MD, c, dialect.comment_table(desired)))
            elif k == "alter_column_comment":
                out.append(_from_change((MD, 0, i, 0), MD, c, dialect.comment_column(
                    desired, _column(desired, c["column"]))))
            elif k in ("grant", "revoke"):
                g = mt.Grant(privilege=c["detail"]["privilege"], to=[c["detail"]["role"]])
                render = dialect.grant if k == "grant" else dialect.revoke
                out.append(_from_change((MD, 1 if k == "grant" else 2, i, 0), MD, c, render(desired, g)))
            elif k == "rebuild_table":
                old = cat_node(uid)
                out.extend(fk_drops(old, i, uid))
                src = dataclasses.replace(old, name=table_renames[uid]["to"]) if uid in table_renames else old
                out.append(_from_change((RB, 0, dep(uid), i), RB, c,
                                        dialect.rebuild_table(src, desired, modes[uid])))
        if uid in r010:
            old = cat_node(uid)
            first = tcs[0]["idx"]
            old_rk = mt.relation_key(old)
            rk = mt.relation_key(desired)
            state["kind"] = "drop_index"
            for j, ix in enumerate(old.indexes):
                out.append(_entry((DC, 3, first, j), DC, "drop_index", "safe", uid, old_rk,
                                  f"drop index {ix.name} on {old_rk}", [],
                                  dialect.drop_index(old, ix.name)))
            state["kind"] = "add_index"
            for j, ix in enumerate(desired.indexes):
                out.append(_entry((IX, 1, first, j), IX, "add_index", "safe", uid, rk,
                                  f"create index {ix.name} on {rk}", [],
                                  dialect.create_index(desired, ix)))
        return out

    entries = []
    rebuild_warnings = []
    for uid, tcs in tables.items():
        if uid in created or uid in dropped:
            try:
                entries.extend(render_table(uid, tcs))
            except unsupported as e:
                errors.append(f"{tcs[0]['relation_key']}: {e}")
                continue
            if uid in created and uid in cyclic_children:
                desired = manifest.nodes[uid]
                rk = mt.relation_key(desired)
                for j, fk in enumerate(desired.foreign_keys):
                    mode = modes[uid].get(fk.name)
                    if mode not in _DECLARED:
                        continue
                    try:
                        sqls = dialect.add_constraint(desired, "foreign_key", fk, mode)
                    except unsupported:
                        errors.append(f"{fk.name}: foreign key cycle cannot be declared on {dname}; "
                                      "set enforcement: test")
                        continue
                    entries.append(_entry((AD, 3, dep(uid), j), AD, "add_constraint", "additive", uid, rk,
                                          f"add foreign_key {fk.name} on {rk}", [], sqls))
            continue
        try:
            entries.extend(render_table(uid, tcs))
            continue
        except unsupported:
            reason = f"{state['kind']} not supported on {dname}"
        desired = manifest.nodes[uid]
        rk = mt.relation_key(desired)
        message = f"rebuild {rk}: {reason} (" + "; ".join(c["message"] for c in tcs) + ")"
        try:
            old = cat_node(uid)
            out = fk_drops(old, tcs[0]["idx"], uid)
            out.append(_entry((RB, 0, dep(uid), tcs[0]["idx"]), RB, "rebuild_table", "destructive",
                              uid, rk, message, [_reason(c) for c in tcs],
                              dialect.rebuild_table(old, desired, modes[uid])))
        except unsupported as e:
            errors.append(f"{rk}: cannot rebuild on {dname}: {e}")
            continue
        entries.extend(out)
        rebuild_warnings.append(f"rebuilding {rk}: {reason}")

    if errors:
        raise PlanError(errors)

    # create_schema
    schemas = sorted({(manifest.nodes[uid].database or "", manifest.nodes[uid].schema) for uid in created})
    for db, schema in schemas:
        key = ".".join(p for p in (db, schema) if p)
        entries.append(_entry((CS, 0, (db, schema), 0), CS, "create_schema", "additive", None, key,
                              f"create schema {key}", [], dialect.create_schema(schema, db or None)))

    main = sorted((e for e in entries if e["phase"] != "validate"), key=lambda e: e["key"])
    first_add = {}
    for pos, e in enumerate(main):
        if e["phase"] == "add_constraint":
            first_add.setdefault(e["unique_id"], pos)
    validations = sorted((e for e in entries if e["phase"] == "validate"),
                         key=lambda e: (first_add.get(e["unique_id"], len(main)), e["vname"]))

    steps = []
    for e in main + validations:
        for sql in e["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=e["phase"], kind=e["kind"],
                classification=e["classification"], unique_id=e["unique_id"],
                relation_key=e["relation_key"], sql=sql, description=e["description"],
                reasons=copy.deepcopy(e["reasons"])))

    constraint_warnings = []
    for e in main:
        if e["warn"]:
            msg = dialect.add_constraint_warning(*e["warn"])
            if msg:
                constraint_warnings.append(msg)

    warnings = (list(_g(cs, "warnings") or []) + planner_warnings
                + rebuild_warnings + constraint_warnings)

    return Plan(
        metadata=mt.new_metadata(),
        project_name=manifest.project_name,
        target_name=manifest.target_name,
        adapter_type=manifest.adapter_type,
        steps=steps,
        summary=_summary(group_steps(steps)),
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement={uid: modes[uid] for uid in entities if uid in selected},
        warnings=warnings,
        unmanaged=list(_g(cs, "unmanaged") or []),
    )


# --------------------------------------------------------------------------
# grouping, rendering and persistence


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
                                classification=sig[2], unique_id=sig[3],
                                description=sig[0], steps=run))
    return groups


def render_sql(p):
    groups = group_steps(p.steps)
    counts = _summary(groups)
    header = "\n".join([
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})",
        f"-- {counts['additive']} additive, {counts['safe']} safe, {counts['destructive']} destructive",
    ])
    blocks = [
        "\n".join([f"-- {g.label} {g.classification}: {g.description}"]
                  + [f"{_g(s, 'sql')};" for s in g.steps])
        for g in groups
    ]
    return "\n\n".join([header] + (blocks or ["-- no changes"])) + "\n"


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
    version = d.get("metadata", {}).get("dmt_schema_version")
    if version != DMT_SCHEMA_VERSION:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
    steps = [
        PlanStep(index=s["index"], phase=s["phase"], kind=s["kind"],
                 classification=s["classification"], unique_id=s["unique_id"],
                 relation_key=s["relation_key"], sql=s["sql"], description=s["description"],
                 reasons=s.get("reasons", []))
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
