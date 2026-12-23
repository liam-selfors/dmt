"""Migration planner: turns the differences between a manifest and a catalog
into an ordered, dialect-rendered deployment plan."""
import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field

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

CLASSIFICATIONS = ("additive", "safe", "destructive")

_BLOCKING = {
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}

_CONSTRAINT_SUB = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}

_REASON_KEYS = ("kind", "column", "constraint", "constraint_kind", "detail", "message")


class PlanError(Exception):
    def __init__(self, messages):
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))

    def __str__(self):
        return "\n".join(self.messages)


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
class StepGroup:
    first: int
    last: int
    label: str
    kind: str
    classification: str
    unique_id: object
    description: str
    steps: list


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


# ---------------------------------------------------------------- helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _find(items, name):
    for item in items or []:
        if str(_get(item, "name")).lower() == str(name).lower():
            return item
    return None


def _first(changes, kind):
    for c in changes:
        if c["kind"] == kind:
            return c
    return None


def _with_name(node, name):
    if isinstance(node, dict):
        out = dict(node)
        out["name"] = name
        return out
    out = copy.copy(node)
    out.name = name
    return out


def _is_unsupported(exc):
    return any(k.__name__ == "UnsupportedOperation" for k in type(exc).__mro__)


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
    package = not os.path.isfile(path)
    if package:
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[os.path.dirname(path)] if package else None
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _change(ch):
    return {
        "kind": _get(ch, "kind"),
        "unique_id": _get(ch, "unique_id"),
        "relation_key": _get(ch, "relation_key"),
        "classification": _get(ch, "classification"),
        "column": _get(ch, "column"),
        "constraint": _get(ch, "constraint"),
        "constraint_kind": _get(ch, "constraint_kind"),
        "detail": dict(_get(ch, "detail") or {}),
        "message": _get(ch, "message"),
    }


def _reason(c):
    return {k: copy.deepcopy(c[k]) for k in _REASON_KEYS}


def _cyclic_child(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _get(item, "unique_id") or _get(item, "child")


def _index_name(c):
    return c["detail"].get("name") or c["constraint"]


def _safe_rebuild(changes, node):
    widens = {
        c["detail"].get("widens")
        for c in changes
        if c["kind"] == "add_constraint" and c["detail"].get("widens")
    }

    def identity(c):
        return bool(_get(_find(_get(node, "columns"), c["column"]), "identity"))

    def trigger(c):
        k = c["kind"]
        return (
            (k == "add_constraint" and bool(c["detail"].get("widens")))
            or (k == "add_column" and identity(c))
            or (k == "drop_constraint" and c["constraint_kind"] == "foreign_key")
        )

    def allowed(c):
        k = c["kind"]
        if k == "add_constraint":
            return bool(c["detail"].get("widens"))
        if k == "drop_constraint":
            return c["detail"].get("name") in widens or c["constraint_kind"] == "foreign_key"
        if k == "add_column":
            return not c["detail"].get("requires_empty_table") or identity(c)
        return k in ("alter_table_comment", "alter_column_comment")

    return any(trigger(c) for c in changes) and all(allowed(c) for c in changes)


# ---------------------------------------------------------------- plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    de = _load(repo_root, "diff-engine", "diff_engine")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    rk = mt.relation_key

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _get(caps, "dialect")
    defaults = _get(manifest, "defaults") or {}
    strict = bool(strict or defaults.get("strict_constraints", False))
    mnodes = _get(manifest, "nodes") or {}
    cnodes = _get(catalog, "nodes") or {}
    phys_key = dialect.variant or dialect.name

    entities = [u for u, n in mnodes.items() if _get(n, "resource_type") == "entity"]
    modes = {}
    problems = []
    for uid in entities:
        node = mnodes[uid]
        resolved = dc.resolve_enforcement(node, caps, strict=strict)
        modes[uid] = dict(_get(resolved, "modes") or {})
        msgs = list(_get(resolved, "errors") or [])
        msgs += list(dialect.validate_physical((_get(node, "physical") or {}).get(phys_key, {})))
        problems += [f"{uid}: {m}" for m in msgs]
    if problems:
        raise PlanError(problems)

    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except ValueError as e:
        if not _is_unsupported(e):
            raise
        raise PlanError([str(e)])
    dialect.bind(manifest)

    changes = [_change(c) for c in (_get(cs, "changes") or [])]
    warnings = list(_get(cs, "warnings") or [])
    unmanaged = list(_get(cs, "unmanaged") or [])
    own_warnings = []

    if select is not None:
        selected = set(select)
        if any(c["kind"] == "drop_table" for c in changes):
            own_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in selected]

    deferred_validation = defaults.get("constraint_validation", "immediate") == "deferred"
    use_not_valid = deferred_validation and bool(_get(caps, "not_valid"))
    if deferred_validation and not use_not_valid:
        own_warnings.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            "constraints are checked when they are added"
        )

    order = list(dg.deploy_order(manifest))
    pos = {u: i for i, u in enumerate(order)}

    tables = {}
    for c in changes:
        tables.setdefault(c["unique_id"], []).append(c)

    created = {u for u, chs in tables.items() if _first(chs, "create_table")}
    dropped = {u for u, chs in tables.items() if _first(chs, "drop_table")}
    cyclic_children = {_cyclic_child(x) for x in dg.cyclic_foreign_keys(manifest)}
    deferred_children = {u for u in created if u in cyclic_children}

    cat_by_key = {rk(n).lower(): n for n in cnodes.values()}

    def catalog_node(uid, chs):
        node = mnodes[uid]
        ren = _first(chs, "rename_table")
        key = rk(_with_name(node, ren["detail"]["from"])) if ren else rk(node)
        return cat_by_key.get(key.lower())

    def blocks(uid, chs):
        node = mnodes[uid]
        for c in chs:
            if c["kind"] in _BLOCKING:
                return True
            if c["kind"] == "add_column" and not _get(_find(_get(node, "columns"), c["column"]), "nullable"):
                return True
        return False

    existing = [u for u in tables if u not in created and u not in dropped]
    blocked = set()
    if _get(caps, "index_blocks_alter"):
        blocked = {u for u in existing if blocks(u, tables[u])}

    def schema_of(uid):
        node = mnodes.get(uid) or cnodes.get(uid)
        return str(_get(node, "schema")).lower()

    add_index_keys = {
        (schema_of(c["unique_id"]), str(_index_name(c)).lower())
        for c in changes
        if c["kind"] == "add_index" and c["unique_id"] not in blocked
    }

    entries = []
    errors = []

    def own(phase, kind, cls, uid, rkey, desc, sqls, sub=0, ord_=0, **extra):
        e = {
            "phase": phase, "sub": sub, "ord": ord_, "kind": kind,
            "classification": cls, "unique_id": uid, "relation_key": rkey,
            "description": desc, "reasons": [], "sqls": list(sqls),
        }
        e.update(extra)
        return e

    def of(c, phase, sqls, sub=0, ord_=0, **extra):
        e = {
            "phase": phase, "sub": sub, "ord": ord_, "kind": c["kind"],
            "classification": c["classification"], "unique_id": c["unique_id"],
            "relation_key": c["relation_key"], "description": c["message"],
            "reasons": [_reason(c)], "sqls": list(sqls),
        }
        e.update(extra)
        return e

    def commit(local):
        for e in local:
            e["seq"] = len(entries)
            entries.append(e)

    def fk_drops(cnode, uid):
        old = rk(cnode)
        out = []
        for fk in _get(cnode, "foreign_keys") or []:
            name = _get(fk, "name")
            out.append(own(
                "drop_constraint", "drop_constraint", "safe", uid, old,
                f"drop foreign_key {name} on {old}",
                dialect.drop_constraint(cnode, "foreign_key", name),
            ))
        return out

    def find_constraint(node, kind, name):
        if kind == "primary_key":
            return _get(node, "primary_key")
        if kind == "unique":
            return _find(_get(node, "unique_keys"), name)
        if kind == "foreign_key":
            return _find(_get(node, "foreign_keys"), name)
        return _find(list(_get(node, "checks") or []) + list(dialect.accepted_value_checks(node)), name)

    def render(c, uid, node, cnode, chs, held):
        k = c["kind"]
        d = c["detail"]
        p = pos.get(uid, len(pos))

        def col():
            return _find(_get(node, "columns"), c["column"])

        if k == "create_table":
            return [of(c, "create_table",
                       dialect.create_table(node, modes[uid], foreign_keys=uid not in deferred_children),
                       ord_=p)]
        if k == "drop_table":
            return [of(c, "drop", dialect.drop_table(cnode), sub=2)]
        if k == "rename_table":
            return [of(c, "rename", dialect.rename_table(cnode, d["to"]), sub=0)]
        if k == "rename_column":
            return [of(c, "rename", dialect.rename_column(node, d["from"], d["to"]), sub=1)]
        if k == "add_column":
            return [of(c, "alter_column", dialect.add_column(node, col()), ord_=p)]
        if k == "alter_column_type":
            desired = col()
            target = _get(desired, "name")
            renamed_from = _get(desired, "renamed_from")
            if renamed_from and any(
                x["kind"] == "rename_column" and str(x["detail"].get("to")).lower() == str(target).lower()
                for x in chs
            ):
                target = renamed_from
            old = _find(_get(cnode, "columns"), target)
            return [of(c, "alter_column", dialect.alter_column_type(node, desired, old=old), ord_=p)]
        if k == "alter_column_nullable":
            return [of(c, "alter_column", dialect.alter_column_nullable(node, col()), ord_=p)]
        if k == "alter_column_default":
            return [of(c, "alter_column", dialect.alter_column_default(node, col()), ord_=p)]
        if k == "drop_column":
            return [of(c, "drop", dialect.drop_column(node, c["column"]), sub=1)]
        if k == "alter_table_comment":
            return [of(c, "metadata", dialect.comment_table(node))]
        if k == "alter_column_comment":
            return [of(c, "metadata", dialect.comment_column(node, col()))]
        if k in ("grant", "revoke"):
            g = mt.Grant(privilege=d.get("privilege"), to=[d.get("role")])
            return [of(c, "metadata", getattr(dialect, k)(node, g))]
        if k == "drop_constraint":
            sub = 0 if c["constraint_kind"] == "foreign_key" else 1
            return [of(c, "drop_constraint", dialect.drop_constraint(cnode, c["constraint_kind"], d["name"]), sub=sub)]
        if k == "add_constraint":
            ck = c["constraint_kind"]
            name = c["constraint"]
            constraint = find_constraint(node, ck, name)
            mode = modes[uid].get(name)
            out = []
            if held and use_not_valid and ck in ("check", "foreign_key") and mode == "native":
                sqls = dialect.add_constraint(node, ck, constraint, mode, not_valid=True)
                new = rk(node)
                out.append(own(
                    "validate", "validate_constraint", "safe", uid, new,
                    f"validate {ck} {name} on {new}",
                    dialect.validate_constraint(node, ck, name), vname=name,
                ))
            else:
                sqls = dialect.add_constraint(node, ck, constraint, mode)
            warning = dialect.add_constraint_warning(node, ck, constraint, mode) if held else None
            out.insert(0, of(c, "add_constraint", sqls, sub=_CONSTRAINT_SUB[ck], warning=warning))
            return out
        if k == "validate_constraint":
            return [of(c, "validate",
                       dialect.validate_constraint(node, c["constraint_kind"], d["name"]),
                       vname=d["name"])]
        if k == "add_index":
            return [of(c, "index", dialect.create_index(node, _find(_get(node, "indexes"), _index_name(c))))]
        if k == "drop_index":
            name = _index_name(c)
            if (schema_of(uid), str(name).lower()) in add_index_keys:
                return [of(c, "drop_constraint", dialect.drop_index(cnode, name), sub=2)]
            return [of(c, "drop", dialect.drop_index(node, name), sub=0)]
        # rebuild_table asked for by the diff
        ren = _first(chs, "rename_table")
        old = _with_name(cnode, ren["detail"]["to"]) if ren else cnode
        out = fk_drops(cnode, uid) if _get(caps, "drop_constraint") else []
        out.append(of(c, "rebuild", dialect.rebuild_table(old, node, modes[uid]), ord_=p))
        return out

    def fk_text(c, node, cnode):
        name = c["detail"]["name"]
        cfk = _find(_get(cnode, "foreign_keys"), name)
        cols = list(_get(cfk, "columns") or [])
        ref_rk = str(_get(cfk, "ref_unique_id"))[len("table."):]
        for dfk in _get(node, "foreign_keys") or []:
            target = mnodes.get(_get(dfk, "ref_unique_id"))
            if (
                target is not None
                and [str(x).lower() for x in _get(dfk, "columns") or []] == [str(x).lower() for x in cols]
                and rk(target).lower() == ref_rk.lower()
            ):
                name = _get(dfk, "name")
                break
        return f"{name} ({', '.join(cols)}) to {ref_rk}"

    def planner_rebuild(uid, node, cnode, chs, failed):
        rkey = chs[0]["relation_key"]
        if failed["kind"] == "drop_constraint" and failed["constraint_kind"] == "foreign_key":
            fks = [
                fk_text(c, node, cnode)
                for c in chs
                if c["kind"] == "drop_constraint" and c["constraint_kind"] == "foreign_key"
            ]
            reason = (
                f"{dname} can't drop the foreign key {', '.join(fks)}, "
                "so the table is recreated without it and every row is copied"
            )
        else:
            reason = f"{failed['kind']} not supported on {dname}"
        message = f"rebuild {rkey}: {reason} ({'; '.join(c['message'] for c in chs)})"
        cls = "safe" if _safe_rebuild(chs, node) else "destructive"
        try:
            local = fk_drops(cnode, uid) if _get(caps, "drop_constraint") else []
            entry = own(
                "rebuild", "rebuild_table", cls, uid, rkey, message,
                dialect.rebuild_table(cnode, node, modes[uid]),
                ord_=pos.get(uid, len(pos)), warning=f"rebuilding {rkey}: {reason}",
            )
        except ValueError as e:
            if not _is_unsupported(e):
                raise
            errors.append(f"{rkey}: cannot rebuild on {dname}: {e}")
            return
        entry["reasons"] = [_reason(c) for c in chs]
        local.append(entry)
        commit(local)

    for uid, chs in tables.items():
        if uid in created:
            node = mnodes[uid]
            try:
                local = []
                for c in chs:
                    local += render(c, uid, node, None, chs, False)
            except ValueError as e:
                if not _is_unsupported(e):
                    raise
                errors.append(f"{chs[0]['relation_key']}: {e}")
            else:
                commit(local)
            if uid in deferred_children:
                new = rk(node)
                local = []
                for fk in _get(node, "foreign_keys") or []:
                    name = _get(fk, "name")
                    mode = modes[uid].get(name)
                    if mode not in ("native", "informational"):
                        continue
                    try:
                        sqls = dialect.add_constraint(node, "foreign_key", fk, mode)
                    except ValueError as e:
                        if not _is_unsupported(e):
                            raise
                        errors.append(
                            f"{name}: foreign key cycle cannot be declared on {dname}; set enforcement: test"
                        )
                        continue
                    local.append(own(
                        "add_constraint", "add_constraint", "additive", uid, new,
                        f"add foreign_key {name} on {new}", sqls, sub=3,
                    ))
                commit(local)
            continue

        if uid in dropped:
            cnode = cnodes[uid]
            try:
                local = fk_drops(cnode, uid)
                for c in chs:
                    local += render(c, uid, None, cnode, chs, False)
            except ValueError as e:
                if not _is_unsupported(e):
                    raise
                errors.append(f"{chs[0]['relation_key']}: {e}")
            else:
                commit(local)
            continue

        node = mnodes[uid]
        cnode = catalog_node(uid, chs)
        held = _first(chs, "rebuild_table") is None
        local = []
        failed = None
        try:
            for c in chs:
                if uid in blocked and c["kind"] in ("add_index", "drop_index"):
                    continue
                failed = c
                local += render(c, uid, node, cnode, chs, held)
        except ValueError as e:
            if not _is_unsupported(e):
                raise
            planner_rebuild(uid, node, cnode, chs, failed)
            continue
        if uid in blocked:
            old = rk(cnode)
            new = rk(node)
            for ix in _get(cnode, "indexes") or []:
                name = _get(ix, "name")
                local.append(own(
                    "drop_constraint", "drop_index", "safe", uid, old,
                    f"drop index {name} on {old}", dialect.drop_index(cnode, name), sub=3,
                ))
            for ix in _get(node, "indexes") or []:
                name = _get(ix, "name")
                local.append(own(
                    "index", "add_index", "safe", uid, new,
                    f"create index {name} on {new}", dialect.create_index(node, ix),
                ))
        commit(local)

    if errors:
        raise PlanError(errors)

    schemas = {}
    for uid in created:
        node = mnodes[uid]
        database = _get(node, "database")
        schema = _get(node, "schema")
        key = f"{database}.{schema}" if database else schema
        schemas[key] = (schema, database)
    for key in sorted(schemas):
        schema, database = schemas[key]
        commit([own(
            "create_schema", "create_schema", "additive", None, key,
            f"create schema {key}", dialect.create_schema(schema, database=database),
        )])

    main = [e for e in entries if e["phase"] != "validate"]
    main.sort(key=lambda e: (PHASES.index(e["phase"]), e["sub"], e["ord"], e["seq"]))
    first_add = {}
    for i, e in enumerate(main):
        if e["phase"] == "add_constraint":
            first_add.setdefault(e["unique_id"], i)
    validations = [e for e in entries if e["phase"] == "validate"]
    validations.sort(key=lambda e: (first_add.get(e["unique_id"], len(main)), str(e["vname"]), e["seq"]))
    ordered = main + validations

    steps = []
    entry_warnings = []
    for e in ordered:
        if e.get("warning"):
            entry_warnings.append(e["warning"])
        for sql in e["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1,
                phase=e["phase"],
                kind=e["kind"],
                classification=e["classification"],
                unique_id=e["unique_id"],
                relation_key=e["relation_key"],
                sql=sql,
                description=e["description"],
                reasons=copy.deepcopy(e["reasons"]),
            ))

    groups = group_steps(steps)
    summary = {cls: sum(1 for g in groups if g.classification == cls) for cls in CLASSIFICATIONS}
    enforcement = {
        uid: modes[uid] for uid in entities if select is None or uid in set(select)
    }

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_get(manifest, "project_name"),
        target_name=_get(manifest, "target_name"),
        adapter_type=_get(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=warnings + own_warnings + entry_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------- output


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
        raise PlanError([f"unsupported dmt_schema_version {version!r} in {path}"])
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


def group_steps(steps):
    runs = []
    for s in steps:
        key = tuple(_get(s, k) for k in ("description", "kind", "classification", "unique_id"))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(s)
        else:
            runs.append((key, [s]))
    groups = []
    for (description, kind, classification, unique_id), run in runs:
        first = _get(run[0], "index")
        last = _get(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(
            first=first,
            last=last,
            label=label,
            kind=kind,
            classification=classification,
            unique_id=unique_id,
            description=description,
            steps=run,
        ))
    return groups


def render_sql(p):
    groups = group_steps(p.steps)
    counts = {cls: sum(1 for g in groups if g.classification == cls) for cls in CLASSIFICATIONS}
    header = (
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
        f"-- {counts['additive']} additive, {counts['safe']} safe, {counts['destructive']} destructive\n"
    )
    blocks = []
    for g in groups:
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        lines += [f"{_get(s, 'sql')};" for s in g.steps]
        blocks.append("\n".join(lines))
    body = "\n\n".join(blocks) if blocks else "-- no changes"
    return header + "\n" + body + "\n"
