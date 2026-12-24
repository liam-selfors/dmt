"""Migration planner: turns the differences between a manifest and a target's
catalog into an ordered, dialect-rendered deployment plan."""
import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field


_PHASES = [
    "create_schema", "drop_constraint", "rename", "create_table", "alter_column",
    "rebuild", "add_constraint", "index", "metadata", "drop", "validate",
]

# kind -> (phase, bucket); a bucket of None means "deploy order of the entity"
_PLACE = {
    "drop_constraint": ("drop_constraint", 2),
    "rename_table": ("rename", 0),
    "rename_column": ("rename", 1),
    "create_table": ("create_table", None),
    "add_column": ("alter_column", None),
    "alter_column_type": ("alter_column", None),
    "alter_column_nullable": ("alter_column", None),
    "alter_column_default": ("alter_column", None),
    "rebuild_table": ("rebuild", None),
    "add_constraint": ("add_constraint", 2),
    "add_index": ("index", 0),
    "alter_table_comment": ("metadata", 0),
    "alter_column_comment": ("metadata", 0),
    "grant": ("metadata", 1),
    "revoke": ("metadata", 2),
    "drop_index": ("drop", 0),
    "drop_column": ("drop", 1),
    "drop_table": ("drop", 2),
    "validate_constraint": ("validate", 0),
}

_AC_BUCKET = {"primary_key": 0, "unique": 0, "check": 1}

_BLOCKING = ("rename_table", "rename_column", "drop_column",
             "alter_column_type", "alter_column_nullable")

_COMMENTS = ("alter_table_comment", "alter_column_comment")

_REASON_FIELDS = ("kind", "column", "constraint", "constraint_kind", "detail", "message")

_CHANGE_FIELDS = ("kind", "unique_id", "relation_key", "classification", "column",
                  "constraint", "constraint_kind", "detail", "message")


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
    relation_key: str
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


@dataclass
class StepGroup:
    first: int
    last: int
    label: str
    kind: str
    classification: str
    unique_id: object
    description: str
    steps: list


# --------------------------------------------------------------------------
# helpers


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _spelling(n):
    return ".".join(p for p in (_g(n, "database"), _g(n, "schema"), _g(n, "name")) if p)


def _named(items, name):
    items = list(items or [])
    found = next((x for x in items if _g(x, "name") == name), None)
    if found is None:
        low = (name or "").lower()
        found = next((x for x in items if (_g(x, "name") or "").lower() == low), None)
    return found


def _constraint(dialect, n, kind, name):
    if kind == "primary_key":
        cands = [_g(n, "primary_key")]
    elif kind == "unique":
        cands = list(_g(n, "unique_keys"))
    elif kind == "foreign_key":
        cands = list(_g(n, "foreign_keys"))
    else:
        cands = list(_g(n, "checks")) + list(dialect.accepted_value_checks(n))
    return next((k for k in cands if k is not None and _g(k, "name") == name), None)


def _norm_change(c):
    d = {f: _g(c, f) for f in _CHANGE_FIELDS}
    d["detail"] = dict(d["detail"])
    return d


def _reason(c):
    return {f: c[f] for f in _REASON_FIELDS}


def _cyclic_children(items, nodes):
    out = set()
    for it in items:
        if isinstance(it, (tuple, list)):
            out.add(it[0])
            continue
        child = None if isinstance(it, str) else (
            _g(it, "child") or _g(it, "child_unique_id") or _g(it, "unique_id"))
        if child is None:
            name = it if isinstance(it, str) else _g(it, "name")
            child = next((u for u, nd in nodes.items()
                          for fk in (_g(nd, "foreign_keys") or [])
                          if fk is it or _g(fk, "name") == name), None)
        out.add(child)
    return out


def _rebuild_safe(chs, n):
    ident = {_g(col, "name") for col in _g(n, "columns") if _g(col, "identity")}
    widened = {c["detail"].get("widens") for c in chs
               if c["kind"] == "add_constraint" and c["detail"].get("widens")}

    def trigger(c):
        return ((c["kind"] == "add_constraint" and bool(c["detail"].get("widens")))
                or (c["kind"] == "add_column" and c["column"] in ident)
                or (c["kind"] == "drop_constraint" and c["constraint_kind"] == "foreign_key"))

    def ok(c):
        k, d = c["kind"], c["detail"]
        if k == "add_constraint":
            return bool(d.get("widens"))
        if k == "drop_constraint":
            return d.get("name") in widened or c["constraint_kind"] == "foreign_key"
        if k == "add_column":
            return not d.get("requires_empty_table") or c["column"] in ident
        return k in _COMMENTS

    return any(trigger(c) for c in chs) and all(ok(c) for c in chs)


# --------------------------------------------------------------------------
# plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    dc = _load(repo_root, "dialect-core", "dialect_core")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    de = _load(repo_root, "diff-engine", "diff_engine")
    unsupported = dc.UnsupportedOperation
    rk = mt.relation_key

    try:
        aligned = dc.align_names(manifest, catalog, dialect)
    except ValueError as e:
        raise PlanError([str(e)]) from e
    manifest, dialect = aligned[0], aligned[1]
    caps = _g(dialect, "capabilities")
    dname = _g(caps, "dialect")
    nodes = _g(manifest, "nodes")
    defaults = _g(manifest, "defaults")

    # catalog without the names that clash by case
    cat_nodes = _g(catalog, "nodes")
    clash = [k for k, cn in cat_nodes.items() if _g(_g(cn, "meta"), "case_clash")]
    cnodes = {k: v for k, v in cat_nodes.items() if k not in clash}
    cat = copy.copy(catalog)
    cat.nodes = cnodes
    clash_names = [_spelling(cat_nodes[k]) for k in clash]

    # enforcement and physical options
    strict_v = strict or defaults.get("strict_constraints", False)
    vkey = _g(dialect, "variant") or _g(dialect, "name")
    modes = {}
    errors = []
    for uid, n in nodes.items():
        if _g(n, "resource_type") != "entity":
            continue
        res = dc.resolve_enforcement(n, caps, strict=strict_v)
        modes[uid] = dict(_g(res, "modes"))
        msgs = list(_g(res, "errors")) + list(
            dialect.validate_physical(_g(n, "physical").get(vkey, {})))
        errors.extend(f"{uid}: {m}" for m in msgs)
    if errors:
        raise PlanError(errors)

    try:
        cs = de.diff(manifest, cat, dialect, modes, previous=previous, repo_root=repo_root)
    except unsupported as e:
        raise PlanError([str(e)]) from e
    dialect.bind(manifest)

    changes = [_norm_change(c) for c in _g(cs, "changes")]
    planner_warnings = []
    if select is not None:
        sel = set(select)
        if any(c["kind"] == "drop_table" for c in changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in sel]
        enforcement = {u: m for u, m in modes.items() if u in sel}
    else:
        enforcement = dict(modes)
    for i, c in enumerate(changes):
        c["_pos"] = i

    deferred = defaults.get("constraint_validation", "immediate") == "deferred"
    use_not_valid = deferred and _g(caps, "not_valid")
    if deferred and not _g(caps, "not_valid"):
        planner_warnings.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            "constraints are checked when they are added")

    tables = {}
    for c in changes:
        tables.setdefault(c["unique_id"], []).append(c)
    created = {c["unique_id"] for c in changes if c["kind"] == "create_table"}
    dropped = {c["unique_id"] for c in changes if c["kind"] == "drop_table"}
    diff_rebuilt = {c["unique_id"] for c in changes if c["kind"] == "rebuild_table"}
    renames = {c["unique_id"]: c for c in changes if c["kind"] == "rename_table"}
    col_renames = {(c["unique_id"], c["detail"]["to"].lower()): c["detail"]["from"]
                   for c in changes if c["kind"] == "rename_column"}
    add_idx = {(_g(nodes.get(c["unique_id"]), "schema"), c["constraint"])
               for c in changes if c["kind"] == "add_index"}

    order = {u: i for i, u in enumerate(
        x if isinstance(x, str) else _g(x, "unique_id") for x in dg.deploy_order(manifest))}
    cyc_children = _cyclic_children(dg.cyclic_foreign_keys(manifest), nodes) & created

    def dorder(uid):
        return order.get(uid, len(order))

    def replaced(c):
        return (c["kind"] == "drop_index"
                and (_g(nodes.get(c["unique_id"]), "schema"), c["detail"]["name"]) in add_idx)

    def nv_applies(c):
        uid = c["unique_id"]
        return bool(use_not_valid
                    and c["constraint_kind"] in ("check", "foreign_key")
                    and modes[uid].get(c["constraint"]) == "native"
                    and uid not in created and uid not in diff_rebuilt)

    def placement(c):
        phase, b = _PLACE[c["kind"]]
        if b is None:
            b = dorder(c["unique_id"])
        if c["kind"] == "drop_constraint" and c["constraint_kind"] == "foreign_key":
            b = 0
        if c["kind"] == "add_constraint":
            b = _AC_BUCKET.get(c["constraint_kind"], 2)
        if replaced(c):
            phase, b = "drop_constraint", 3
        return phase, (b, c["_pos"])

    def mk(phase, key, kind, cls, uid, rel, desc, reasons, sqls):
        return {"phase": phase, "key": key, "kind": kind, "cls": cls, "uid": uid,
                "rk": rel, "desc": desc, "reasons": reasons, "sqls": list(sqls)}

    def mk_change(c, sqls):
        phase, key = placement(c)
        return mk(phase, key, c["kind"], c["classification"], c["unique_id"],
                  c["relation_key"], c["message"], [_reason(c)], sqls)

    def fk_drops(cn, uid, pos):
        if not _g(caps, "drop_constraint"):
            return []
        old = rk(cn)
        return [mk("drop_constraint", (1, pos, j), "drop_constraint", "safe", uid, old,
                   f"drop foreign_key {_g(fk, 'name')} on {old}", [],
                   dialect.drop_constraint(cn, "foreign_key", _g(fk, "name")))
                for j, fk in enumerate(_g(cn, "foreign_keys"))]

    def find_catalog(n, uid):
        probe = copy.copy(n)
        probe.name = renames[uid]["detail"]["from"] if uid in renames else _g(n, "name")
        exact = _spelling(probe)
        found = next((x for x in cnodes.values() if _spelling(x) == exact), None)
        if found is None:
            want = rk(probe).lower()
            found = next((x for x in cnodes.values() if rk(x).lower() == want), None)
        return found

    def render(c, n, cn):
        k, det, uid = c["kind"], c["detail"], c["unique_id"]
        if k == "create_table":
            return dialect.create_table(n, modes[uid], foreign_keys=uid not in cyc_children)
        if k == "drop_table":
            return dialect.drop_table(cn)
        if k == "rename_table":
            return dialect.rename_table(cn, det["to"])
        if k == "rebuild_table":
            old = cn
            if uid in renames:
                old = copy.copy(cn)
                old.name = renames[uid]["detail"]["to"]
            return dialect.rebuild_table(old, n, modes[uid])
        if k == "add_column":
            return dialect.add_column(n, _named(_g(n, "columns"), c["column"]))
        if k == "drop_column":
            return dialect.drop_column(n, c["column"])
        if k == "rename_column":
            return dialect.rename_column(n, det["from"], det["to"])
        if k == "alter_column_type":
            col = _named(_g(n, "columns"), c["column"])
            src = col_renames.get((uid, _g(col, "name").lower()), _g(col, "name"))
            return dialect.alter_column_type(n, col, old=_named(_g(cn, "columns"), src))
        if k == "alter_column_nullable":
            return dialect.alter_column_nullable(n, _named(_g(n, "columns"), c["column"]))
        if k == "alter_column_default":
            return dialect.alter_column_default(n, _named(_g(n, "columns"), c["column"]))
        if k == "alter_table_comment":
            return dialect.comment_table(n)
        if k == "alter_column_comment":
            return dialect.comment_column(n, _named(_g(n, "columns"), c["column"]))
        if k == "add_constraint":
            kc = c["constraint_kind"]
            con = _constraint(dialect, n, kc, c["constraint"])
            m = modes[uid].get(c["constraint"])
            if nv_applies(c):
                return dialect.add_constraint(n, kc, con, m, not_valid=True)
            return dialect.add_constraint(n, kc, con, m)
        if k == "drop_constraint":
            return dialect.drop_constraint(cn, c["constraint_kind"], det["name"])
        if k == "validate_constraint":
            return dialect.validate_constraint(n, c["constraint_kind"], det["name"])
        if k == "add_index":
            return dialect.create_index(n, _named(_g(n, "indexes"), c["constraint"]))
        if k == "drop_index":
            return dialect.drop_index(cn if replaced(c) else n, det["name"])
        g = mt.Grant(privilege=det["privilege"], to=[det["role"]])
        return getattr(dialect, k)(n, g)

    def fk_desc(c, n, cn):
        cfk = _named(_g(cn, "foreign_keys"), c["detail"]["name"])
        cols = list(_g(cfk, "columns"))
        ref = _g(cfk, "ref_unique_id").split(".", 1)[1]
        name = _g(cfk, "name")
        low = [x.lower() for x in cols]
        for dfk in _g(n, "foreign_keys"):
            if ([x.lower() for x in _g(dfk, "columns")] == low
                    and rk(nodes[_g(dfk, "ref_unique_id")]).lower() == ref.lower()):
                name = _g(dfk, "name")
                break
        return f"{name} ({', '.join(cols)}) to {ref}"

    def blocks_alter(c, n):
        return c["kind"] in _BLOCKING or (
            c["kind"] == "add_column"
            and not _g(_named(_g(n, "columns"), c["column"]), "nullable"))

    units = []
    for uid, chs in tables.items():
        n = nodes.get(uid)
        if uid in dropped or uid in created:
            cn = cnodes.get(uid)
            try:
                pre = fk_drops(cn, uid, chs[0]["_pos"]) if uid in dropped else []
                rendered = [(c, render(c, n, cn)) for c in chs]
            except unsupported as e:
                errors.append(f"{chs[0]['relation_key']}: {e}")
                continue
            units.extend(pre)
            units.extend(mk_change(c, s) for c, s in rendered)
            if uid in cyc_children:
                new = rk(n)
                for j, fk in enumerate(_g(n, "foreign_keys")):
                    m = modes[uid].get(_g(fk, "name"))
                    if m not in ("native", "informational"):
                        continue
                    try:
                        sqls = dialect.add_constraint(n, "foreign_key", fk, m)
                    except unsupported:
                        errors.append(f"{_g(fk, 'name')}: foreign key cycle cannot be declared "
                                      f"on {dname}; set enforcement: test")
                        continue
                    units.append(mk("add_constraint", (3, dorder(uid), j), "add_constraint",
                                    "additive", uid, new,
                                    f"add foreign_key {_g(fk, 'name')} on {new}", [], sqls))
            continue

        cn = find_catalog(n, uid)
        rendered = []
        failed = None
        for c in chs:
            try:
                pre = fk_drops(cn, uid, c["_pos"]) if c["kind"] == "rebuild_table" else []
                rendered.append((c, render(c, n, cn), pre))
            except unsupported:
                failed = c
                break

        if failed is not None:
            rel = chs[0]["relation_key"]
            if failed["kind"] == "drop_constraint" and failed["constraint_kind"] == "foreign_key":
                fks = ", ".join(fk_desc(c, n, cn) for c in chs
                                if c["kind"] == "drop_constraint"
                                and c["constraint_kind"] == "foreign_key")
                reason = (f"{dname} can't drop the foreign key {fks}, so the table is "
                          "recreated without it and every row is copied")
            else:
                reason = f"{failed['kind']} not supported on {dname}"
            cls = "safe" if _rebuild_safe(chs, n) else "destructive"
            msg = f"rebuild {rel}: {reason} ({'; '.join(c['message'] for c in chs)})"
            try:
                pre = fk_drops(cn, uid, chs[0]["_pos"])
                sqls = dialect.rebuild_table(cn, n, modes[uid])
            except unsupported as e:
                errors.append(f"{rel}: cannot rebuild on {dname}: {e}")
                continue
            planner_warnings.append(f"rebuilding {rel}: {reason}")
            units.extend(pre)
            units.append(mk("rebuild", (dorder(uid), chs[0]["_pos"]), "rebuild_table", cls,
                            uid, rel, msg, [_reason(c) for c in chs], sqls))
            continue

        blocks = bool(_g(caps, "index_blocks_alter")) and uid not in diff_rebuilt and any(
            blocks_alter(c, n) for c in chs)
        new = rk(n)
        for c, sqls, pre in rendered:
            if blocks and c["kind"] in ("add_index", "drop_index"):
                continue
            units.extend(pre)
            u = mk_change(c, sqls)
            if c["kind"] == "validate_constraint":
                u["vname"] = c["detail"]["name"]
            if c["kind"] == "add_constraint" and uid not in diff_rebuilt:
                u["warn"] = c
            units.append(u)
            if c["kind"] == "add_constraint" and nv_applies(c):
                kc, name = c["constraint_kind"], c["constraint"]
                v = mk("validate", None, "validate_constraint", "safe", uid, new,
                       f"validate {kc} {name} on {new}", [],
                       dialect.validate_constraint(n, kc, name))
                v["vname"] = name
                units.append(v)
        if blocks:
            old = rk(cn)
            p = chs[0]["_pos"]
            for j, ix in enumerate(_g(cn, "indexes")):
                units.append(mk("drop_constraint", (4, p, j), "drop_index", "safe", uid, old,
                                f"drop index {_g(ix, 'name')} on {old}", [],
                                dialect.drop_index(cn, _g(ix, "name"))))
            for j, ix in enumerate(_g(n, "indexes")):
                units.append(mk("index", (1, p, j), "add_index", "safe", uid, new,
                                f"create index {_g(ix, 'name')} on {new}", [],
                                dialect.create_index(n, ix)))

    if errors:
        raise PlanError(errors)

    schemas = {}
    for uid in created:
        nd = nodes[uid]
        db, sc = _g(nd, "database"), _g(nd, "schema")
        schemas[f"{db}.{sc}" if db else sc] = (sc, db)
    for j, key in enumerate(sorted(schemas)):
        sc, db = schemas[key]
        units.append(mk("create_schema", (j,), "create_schema", "additive", None, key,
                        f"create schema {key}", [], dialect.create_schema(sc, db)))

    phase_ix = {p: i for i, p in enumerate(_PHASES)}
    main = sorted((u for u in units if u["phase"] != "validate"),
                  key=lambda u: (phase_ix[u["phase"]], u["key"]))
    ac_pos = {}
    for i, u in enumerate(main):
        if u["phase"] == "add_constraint":
            ac_pos.setdefault(u["uid"], i)
    vals = sorted((u for u in units if u["phase"] == "validate"),
                  key=lambda u: (ac_pos.get(u["uid"], len(main)), u["vname"]))
    ordered = main + vals

    for u in ordered:
        c = u.get("warn")
        if c is None:
            continue
        uid, kc = c["unique_id"], c["constraint_kind"]
        n = nodes[uid]
        msg = dialect.add_constraint_warning(
            n, kc, _constraint(dialect, n, kc, c["constraint"]), modes[uid].get(c["constraint"]))
        if msg:
            planner_warnings.append(msg)

    steps = []
    for u in ordered:
        for s in u["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=u["phase"], kind=u["kind"],
                classification=u["cls"], unique_id=u["uid"], relation_key=u["rk"],
                sql=s, description=u["desc"], reasons=copy.deepcopy(u["reasons"])))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for g in group_steps(steps):
        summary[g.classification] += 1

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_g(manifest, "project_name"),
        target_name=_g(manifest, "target_name"),
        adapter_type=_g(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=list(_g(cs, "warnings")) + planner_warnings,
        unmanaged=sorted(list(_g(cs, "unmanaged")) + clash_names),
    )


# --------------------------------------------------------------------------
# serialization and rendering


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
        raise PlanError([f"plan file not found: {path}"])
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    version = d["metadata"].get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
    steps = [PlanStep(index=s["index"], phase=s["phase"], kind=s["kind"],
                      classification=s["classification"], unique_id=s["unique_id"],
                      relation_key=s["relation_key"], sql=s["sql"],
                      description=s["description"], reasons=s.get("reasons", []))
             for s in d["steps"]]
    return Plan(metadata=d["metadata"], project_name=d["project_name"],
                target_name=d["target_name"], adapter_type=d["adapter_type"],
                steps=steps, summary=d["summary"], has_destructive=d["has_destructive"],
                enforcement=d["enforcement"], warnings=d["warnings"],
                unmanaged=d["unmanaged"])


def group_steps(steps):
    runs = []
    for s in steps:
        sig = (_g(s, "description"), _g(s, "kind"), _g(s, "classification"), _g(s, "unique_id"))
        if runs and runs[-1][0] == sig:
            runs[-1][1].append(s)
        else:
            runs.append((sig, [s]))
    out = []
    for sig, run in runs:
        first, last = _g(run[0], "index"), _g(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        out.append(StepGroup(first=first, last=last, label=label, kind=sig[1],
                             classification=sig[2], unique_id=sig[3],
                             description=sig[0], steps=run))
    return out


def render_sql(p):
    s = p.summary
    lines = [f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})",
             f"-- {s['additive']} additive, {s['safe']} safe, {s['destructive']} destructive"]
    groups = group_steps(p.steps)
    if not groups:
        lines.append("-- no changes")
    for g in groups:
        lines.append("")
        lines.append(f"-- {g.label} {g.classification}: {g.description}")
        for st in g.steps:
            lines.append(f"{_g(st, 'sql')};")
    return "\n".join(lines) + "\n"
