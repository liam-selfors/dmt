"""Migration planner: turns a manifest/catalog diff into an ordered, dialect-rendered plan."""
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_SCHEMA_VERSION = 1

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

_BLOCK_KINDS = {
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}

_CREATED_SKIP = {"add_index", "alter_table_comment", "alter_column_comment"}

_ADD_SUB = {"primary_key": 0, "unique": 0, "check": 1}


class PlanError(Exception):
    """A plan cannot be built; `messages` lists every reason."""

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
    reasons: List[dict] = field(default_factory=list)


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


# --------------------------------------------------------------------------
# dependency loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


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
    if mod is not None:
        mfile = getattr(mod, "__file__", None)
        if mfile and os.path.realpath(mfile) == real:
            return mod
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _lower(text):
    return (text or "").lower()


def _col(node, name):
    return next((c for c in node.columns if _lower(c.name) == _lower(name)), None)


def _named(items, name):
    return next((x for x in items if _g(x, "name") == name), None)


def _reason(ch):
    return {
        "kind": _g(ch, "kind"),
        "column": _g(ch, "column"),
        "constraint": _g(ch, "constraint"),
        "constraint_kind": _g(ch, "constraint_kind"),
        "detail": dict(_g(ch, "detail") or {}),
        "message": _g(ch, "message"),
    }


def _cycle_children(manifest, items):
    out = set()
    for it in items:
        if isinstance(it, (tuple, list)):
            out.add(it[0])
            continue
        uid = _g(it, "unique_id") or _g(it, "child")
        if uid is None:
            uid = next(
                (u for u, n in manifest.nodes.items() if any(fk == it for fk in n.foreign_keys)),
                None,
            )
        out.add(uid)
    return out


def _rebuild_is_safe(changes):
    widened = set()
    for ch in changes:
        detail = _g(ch, "detail") or {}
        if _g(ch, "kind") == "add_constraint" and detail.get("widens"):
            widened.add(detail.get("widens"))
    if not widened:
        return False
    for ch in changes:
        kind = _g(ch, "kind")
        detail = _g(ch, "detail") or {}
        if kind == "add_constraint" and detail.get("widens"):
            continue
        if kind == "drop_constraint" and detail.get("name") in widened:
            continue
        if kind == "add_column" and not detail.get("requires_empty_table"):
            continue
        if kind in ("alter_table_comment", "alter_column_comment"):
            continue
        return False
    return True


# --------------------------------------------------------------------------
# plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    de = _load(repo_root, "diff-engine", "diff_engine")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    unsupported = dc.UnsupportedOperation

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _g(caps, "dialect")
    defaults = manifest.defaults or {}
    strict = bool(strict or defaults.get("strict_constraints", False))
    phys_key = dialect.variant or dialect.name

    # R-PLAN-001
    entity_ids = [u for u, n in manifest.nodes.items() if n.resource_type == "entity"]
    modes = {}
    errors = []
    for uid in entity_ids:
        node = manifest.nodes[uid]
        res = dc.resolve_enforcement(node, caps, strict=strict)
        modes[uid] = dict(_g(res, "modes") or {})
        msgs = list(_g(res, "errors") or [])
        msgs += list(dialect.validate_physical(node.physical.get(phys_key, {})))
        errors.extend(f"{uid}: {m}" for m in msgs)
    if errors:
        raise PlanError(errors)

    # R-PLAN-002
    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except unsupported as exc:
        raise PlanError([str(exc)]) from exc
    dialect.bind(manifest)  # the diff may have used the dialect; rendering needs the manifest
    changes = list(_g(cs, "changes") or [])
    diff_warnings = list(_g(cs, "warnings") or [])
    unmanaged = list(_g(cs, "unmanaged") or [])
    pw = []

    # R-PLAN-006
    if select is not None:
        selected = set(select)
        if any(_g(c, "kind") == "drop_table" for c in changes):
            pw.append("drop_table changes are skipped when selecting")
        changes = [
            c for c in changes
            if _g(c, "kind") != "drop_table" and _g(c, "unique_id") in selected
        ]

    # R-PLAN-013 setup
    deferred = defaults.get("constraint_validation", "immediate") == "deferred"
    use_not_valid = deferred and _g(caps, "not_valid")
    if deferred and not _g(caps, "not_valid"):
        pw.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            "constraints are checked when they are added"
        )

    order = list(dg.deploy_order(manifest))
    dpos = {u: i for i, u in enumerate(order)}
    far = len(order)
    cyc_children = _cycle_children(manifest, dg.cyclic_foreign_keys(manifest))

    by_uid = {}
    drops = []
    for i, ch in enumerate(changes):
        if _g(ch, "kind") == "drop_table":
            drops.append((i, ch))
        else:
            by_uid.setdefault(_g(ch, "unique_id"), []).append((i, ch))
    created = {
        u for u, chs in by_uid.items() if any(_g(c, "kind") == "create_table" for _, c in chs)
    }
    table_order = sorted(by_uid, key=lambda u: (dpos.get(u, far), by_uid[u][0][0]))

    cat_by_key = {}
    for n in catalog.nodes.values():
        cat_by_key.setdefault(mt.relation_key(n).lower(), n)

    def cat_node(uid, chs):
        d = manifest.nodes[uid]
        for _, ch in chs:
            if _g(ch, "kind") == "rename_table":
                d = dataclasses.replace(d, name=(_g(ch, "detail") or {})["from"])
        return cat_by_key.get(mt.relation_key(d).lower())

    # R-PLAN-010: tables whose indexes block alterations
    blocked = set()
    for uid, chs in by_uid.items():
        kinds = {_g(c, "kind") for _, c in chs}
        if (
            _g(caps, "index_blocks_alter")
            and uid not in created
            and "rebuild_table" not in kinds
            and kinds & _BLOCK_KINDS
        ):
            blocked.add(uid)

    # replaced indexes: (schema, name) of every planned add_index
    added_idx = set()
    for uid, chs in by_uid.items():
        if uid in blocked or uid in created:
            continue
        for _, ch in chs:
            if _g(ch, "kind") == "add_index":
                added_idx.add((_lower(manifest.nodes[uid].schema), _lower(_g(ch, "constraint"))))

    def item(phase, key, sqls, kind, cls, uid, rel, desc, reasons, vname=None, acw=None):
        return {
            "phase": phase,
            "key": key,
            "uid": uid,
            "vname": vname,
            "acw": acw,
            "steps": [
                {
                    "phase": phase,
                    "kind": kind,
                    "classification": cls,
                    "unique_id": uid,
                    "relation_key": rel,
                    "sql": sql,
                    "description": desc,
                    "reasons": reasons,
                }
                for sql in sqls
            ],
        }

    def citem(phase, key, sqls, ch, **kw):
        return item(
            phase, key, sqls, _g(ch, "kind"), _g(ch, "classification"), _g(ch, "unique_id"),
            _g(ch, "relation_key"), _g(ch, "message"), [_reason(ch)], **kw,
        )

    def fk_drops(c, uid, i, pos):
        rel = mt.relation_key(c)
        return [
            item(
                "drop_constraint", (0, pos, i, j),
                dialect.drop_constraint(c, "foreign_key", fk.name),
                "drop_constraint", "safe", uid, rel, f"drop foreign_key {fk.name} on {rel}", [],
            )
            for j, fk in enumerate(c.foreign_keys)
        ]

    def render(i, ch, uid, d, c, existing, renamed, rcols):
        kind = _g(ch, "kind")
        detail = _g(ch, "detail") or {}
        ckind = _g(ch, "constraint_kind")
        column = _g(ch, "column")
        pos = dpos.get(uid, far)
        if kind == "create_table":
            sqls = dialect.create_table(d, modes[uid], foreign_keys=uid not in cyc_children)
            return [citem("create_table", (0, pos, i, 0), sqls, ch)]
        if kind == "rename_table":
            return [citem("rename", (0, pos, i, 0), dialect.rename_table(c, detail["to"]), ch)]
        if kind == "rename_column":
            sqls = dialect.rename_column(d, detail["from"], detail["to"])
            return [citem("rename", (1, pos, i, 0), sqls, ch)]
        if kind == "add_column":
            return [citem("alter_column", (0, pos, i, 0), dialect.add_column(d, _col(d, column)), ch)]
        if kind == "alter_column_type":
            col = _col(d, column)
            old_name = col.renamed_from if _lower(col.name) in rcols else col.name
            sqls = dialect.alter_column_type(d, col, old=_col(c, old_name))
            return [citem("alter_column", (0, pos, i, 0), sqls, ch)]
        if kind == "alter_column_nullable":
            sqls = dialect.alter_column_nullable(d, _col(d, column))
            return [citem("alter_column", (0, pos, i, 0), sqls, ch)]
        if kind == "alter_column_default":
            sqls = dialect.alter_column_default(d, _col(d, column))
            return [citem("alter_column", (0, pos, i, 0), sqls, ch)]
        if kind == "drop_column":
            return [citem("drop", (1, pos, i, 0), dialect.drop_column(d, column), ch)]
        if kind == "rebuild_table":
            old = dataclasses.replace(c, name=d.name) if renamed else c
            out = fk_drops(c, uid, i, pos)
            out.append(citem("rebuild", (0, pos, i, 0), dialect.rebuild_table(old, d, modes[uid]), ch))
            return out
        if kind == "add_constraint":
            k = _named(
                [d.primary_key] + list(d.unique_keys) + list(d.foreign_keys) + list(d.checks)
                + list(dialect.accepted_value_checks(d)),
                _g(ch, "constraint"),
            )
            name = _g(k, "name")
            mode = modes[uid][name]
            extra = []
            if existing and use_not_valid and ckind in ("check", "foreign_key") and mode == "native":
                sqls = dialect.add_constraint(d, ckind, k, mode, not_valid=True)
                rel = mt.relation_key(d)
                extra.append(item(
                    "validate", None, dialect.validate_constraint(d, ckind, name),
                    "validate_constraint", "safe", uid, rel, f"validate {ckind} {name} on {rel}", [],
                    vname=name,
                ))
            else:
                sqls = dialect.add_constraint(d, ckind, k, mode)
            acw = (d, ckind, k, mode) if existing else None
            sub = _ADD_SUB.get(ckind, 2)
            return [citem("add_constraint", (sub, pos, i, 0), sqls, ch, acw=acw)] + extra
        if kind == "drop_constraint":
            sub = 0 if ckind == "foreign_key" else 1
            sqls = dialect.drop_constraint(c, ckind, detail["name"])
            return [citem("drop_constraint", (sub, pos, i, 0), sqls, ch)]
        if kind == "validate_constraint":
            sqls = dialect.validate_constraint(d, ckind, detail["name"])
            return [citem("validate", None, sqls, ch, vname=detail["name"])]
        if kind == "add_index":
            ix = _named(d.indexes, _g(ch, "constraint"))
            return [citem("index", (0, pos, i, 0), dialect.create_index(d, ix), ch)]
        if kind == "drop_index":
            name = detail["name"]
            if (_lower(c.schema), _lower(name)) in added_idx:
                return [citem("drop_constraint", (2, pos, i, 0), dialect.drop_index(c, name), ch)]
            return [citem("drop", (0, pos, i, 0), dialect.drop_index(d, name), ch)]
        if kind == "alter_table_comment":
            return [citem("metadata", (0, pos, i, 0), dialect.comment_table(d), ch)]
        if kind == "alter_column_comment":
            sqls = dialect.comment_column(d, _col(d, column))
            return [citem("metadata", (0, pos, i, 0), sqls, ch)]
        grant = mt.Grant(privilege=detail["privilege"], to=[detail["role"]])
        fn = dialect.grant if kind == "grant" else dialect.revoke
        return [citem("metadata", (0, pos, i, 0), fn(d, grant), ch)]

    items = []

    for uid in table_order:
        chs = by_uid[uid]
        d = manifest.nodes[uid]
        pos = dpos.get(uid, far)
        i0 = chs[0][0]
        rel = _g(chs[0][1], "relation_key")

        if uid in created:
            # R-PLAN-015 / R-PLAN-004
            tbl = []
            try:
                for i, ch in chs:
                    if _g(ch, "kind") in _CREATED_SKIP:
                        continue
                    tbl.extend(render(i, ch, uid, d, None, False, False, set()))
            except unsupported as exc:
                errors.append(f"{rel}: {exc}")
                continue
            if uid in cyc_children:
                new = mt.relation_key(d)
                for j, fk in enumerate(d.foreign_keys):
                    mode = modes[uid][fk.name]
                    if mode not in ("native", "informational"):
                        continue
                    try:
                        sqls = dialect.add_constraint(d, "foreign_key", fk, mode)
                    except unsupported:
                        errors.append(
                            f"{fk.name}: foreign key cycle cannot be declared on {dname}; "
                            "set enforcement: test"
                        )
                        continue
                    tbl.append(item(
                        "add_constraint", (3, pos, i0, j), sqls, "add_constraint", "additive",
                        uid, new, f"add foreign_key {fk.name} on {new}", [],
                    ))
            items.extend(tbl)
            continue

        # existing table: R-PLAN-005 / R-PLAN-010 / R-PLAN-014
        c = cat_node(uid, chs)
        kinds = [_g(ch, "kind") for _, ch in chs]
        renamed = "rename_table" in kinds
        existing = "rebuild_table" not in kinds
        rcols = {
            _lower((_g(ch, "detail") or {})["to"])
            for _, ch in chs if _g(ch, "kind") == "rename_column"
        }
        tbl = []
        cur = None
        failed = None
        try:
            for i, ch in chs:
                cur = _g(ch, "kind")
                if uid in blocked and cur in ("add_index", "drop_index"):
                    continue
                tbl.extend(render(i, ch, uid, d, c, existing, renamed, rcols))
            if uid in blocked:
                old_rel = mt.relation_key(c)
                new_rel = mt.relation_key(d)
                cur = "drop_index"
                for j, ix in enumerate(c.indexes):
                    tbl.append(item(
                        "drop_constraint", (3, pos, i0, j), dialect.drop_index(c, ix.name),
                        "drop_index", "safe", uid, old_rel, f"drop index {ix.name} on {old_rel}", [],
                    ))
                cur = "add_index"
                for j, ix in enumerate(d.indexes):
                    tbl.append(item(
                        "index", (0, pos, i0, j), dialect.create_index(d, ix),
                        "add_index", "safe", uid, new_rel, f"create index {ix.name} on {new_rel}", [],
                    ))
        except unsupported:
            failed = cur

        if failed is not None:
            replaced = [ch for _, ch in chs]
            reason = f"{failed} not supported on {dname}"
            text = f"rebuild {rel}: {reason} ({'; '.join(_g(ch, 'message') for ch in replaced)})"
            cls = "safe" if _rebuild_is_safe(replaced) else "destructive"
            try:
                tbl = fk_drops(c, uid, i0, pos)
                tbl.append(item(
                    "rebuild", (0, pos, i0, 0), dialect.rebuild_table(c, d, modes[uid]),
                    "rebuild_table", cls, uid, rel, text, [_reason(ch) for ch in replaced],
                ))
            except unsupported as exc:
                errors.append(f"{rel}: cannot rebuild on {dname}: {exc}")
                continue
            pw.append(f"rebuilding {rel}: {reason}")
        items.extend(tbl)

    for i, ch in drops:
        c = catalog.nodes[_g(ch, "unique_id")]
        try:
            tbl = fk_drops(c, _g(ch, "unique_id"), i, far)
            tbl.append(citem("drop", (2, far, i, 0), dialect.drop_table(c), ch))
        except unsupported as exc:
            errors.append(f"{_g(ch, 'relation_key')}: {exc}")
            continue
        items.extend(tbl)

    if errors:
        raise PlanError(errors)

    schemas = sorted(
        {(manifest.nodes[u].database, manifest.nodes[u].schema) for u in created},
        key=lambda p: (p[0] or "", p[1] or ""),
    )
    for j, (db, sch) in enumerate(schemas):
        rk = f"{db}.{sch}" if db else sch
        items.append(item(
            "create_schema", (0, 0, j, 0), dialect.create_schema(sch, db),
            "create_schema", "additive", None, rk, f"create schema {rk}", [],
        ))

    rest = sorted(
        (it for it in items if it["phase"] != "validate"),
        key=lambda it: (PHASES.index(it["phase"]),) + it["key"],
    )
    first_ac = {}
    for n, it in enumerate(rest):
        if it["phase"] == "add_constraint":
            first_ac.setdefault(it["uid"], n)
    val = sorted(
        (it for it in items if it["phase"] == "validate"),
        key=lambda it: (first_ac.get(it["uid"], len(rest)), dpos.get(it["uid"], far), it["vname"]),
    )
    ordered = rest + val

    # R-PLAN-012
    for it in ordered:
        if it["acw"] is not None:
            msg = dialect.add_constraint_warning(*it["acw"])
            if msg:
                pw.append(msg)

    steps = [
        PlanStep(index=n, **st)
        for n, st in enumerate((st for it in ordered for st in it["steps"]), start=1)
    ]
    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for g in group_steps(steps):
        summary[g.classification] += 1

    enforcement = {
        u: dict(modes[u]) for u in entity_ids if select is None or u in select
    }

    return Plan(
        metadata=mt.new_metadata(),
        project_name=manifest.project_name,
        target_name=manifest.target_name,
        adapter_type=manifest.adapter_type,
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=diff_warnings + pw,
        unmanaged=unmanaged,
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
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except FileNotFoundError:
        raise PlanError([f"{path}: plan file not found"]) from None
    version = (d.get("metadata") or {}).get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
    steps = [
        PlanStep(
            index=s.get("index"),
            phase=s.get("phase"),
            kind=s.get("kind"),
            classification=s.get("classification"),
            unique_id=s.get("unique_id"),
            relation_key=s.get("relation_key"),
            sql=s.get("sql"),
            description=s.get("description"),
            reasons=list(s.get("reasons", [])),
        )
        for s in d.get("steps", [])
    ]
    return Plan(
        metadata=d.get("metadata"),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        steps=steps,
        summary=d.get("summary", {}),
        has_destructive=d.get("has_destructive", False),
        enforcement=d.get("enforcement", {}),
        warnings=d.get("warnings", []),
        unmanaged=d.get("unmanaged", []),
    )


def group_steps(steps):
    runs = []
    for st in steps:
        key = (
            _g(st, "description"),
            _g(st, "kind"),
            _g(st, "classification"),
            _g(st, "unique_id"),
        )
        if runs and runs[-1][0] == key:
            runs[-1][1].append(st)
        else:
            runs.append((key, [st]))
    groups = []
    for (desc, kind, cls, uid), run in runs:
        first = _g(run[0], "index")
        last = _g(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(
            first=first, last=last, label=label, kind=kind, classification=cls,
            unique_id=uid, description=desc, steps=list(run),
        ))
    return groups


def render_sql(p):
    s = p.summary
    header = [
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})",
        f"-- {s.get('additive', 0)} additive, {s.get('safe', 0)} safe, "
        f"{s.get('destructive', 0)} destructive",
    ]
    groups = group_steps(p.steps)
    if not groups:
        return "\n".join(header + ["-- no changes"]) + "\n"
    blocks = []
    for g in groups:
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        lines.extend(f"{_g(st, 'sql')};" for st in g.steps)
        blocks.append("\n".join(lines))
    return "\n".join(header) + "\n\n" + "\n\n".join(blocks) + "\n"
