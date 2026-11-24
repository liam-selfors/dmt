"""Migration planner: turns a manifest/catalog diff into an ordered,
dialect-rendered deployment plan (plan.json / plan.sql)."""

import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

_SCHEMA_VERSION = 1

_BLOCKING = ("rename_table", "rename_column", "drop_column",
             "alter_column_type", "alter_column_nullable")
_ALTER_COLUMN = ("add_column", "alter_column_type", "alter_column_nullable",
                 "alter_column_default")
_CREATED_SKIP = ("add_index", "alter_table_comment", "alter_column_comment")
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

def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    package = not os.path.isfile(flat)
    path = os.path.realpath(os.path.join(base, modname, "__init__.py") if package else flat)
    existing = sys.modules.get(modname)
    if existing is not None and getattr(existing, "__file__", None) \
            and os.path.realpath(existing.__file__) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if package else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _find(items, name):
    for x in items:
        if str(_get(x, "name")).lower() == str(name).lower():
            return x
    return None


def _cycle_child(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _get(item, "unique_id") or _get(item, "child")


def _catalog_node(by_rk, mt, desired, group):
    name = _get(desired, "name")
    for _, ch in group:
        if _get(ch, "kind") == "rename_table":
            name = _get(_get(ch, "detail"), "from")
    probe = copy.copy(desired)
    probe.name = name
    return by_rk.get(str(mt.relation_key(probe)).lower())


# ---------------------------------------------------------------- plan

def plan(manifest, catalog, dialect, *, previous=None, select=None,
         strict=False, repo_root=None):
    dc = _load("dialect-core", "dialect_core", repo_root)
    de = _load("diff-engine", "diff_engine", repo_root)
    dg = _load("dependency-graph", "dependency_graph", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    unsupported = dc.UnsupportedOperation

    caps = _get(dialect, "capabilities")
    dname = _get(caps, "dialect")
    nodes = _get(manifest, "nodes")
    strict_flag = bool(strict or _get(_get(manifest, "defaults"), "strict_constraints", False))
    phys_key = _get(dialect, "variant") or _get(dialect, "name")

    # R-PLAN-001: enforcement and physical validation
    entities = [u for u, n in nodes.items() if _get(n, "resource_type") == "entity"]
    modes, errors = {}, []
    for uid in entities:
        node = nodes[uid]
        res = dc.resolve_enforcement(node, caps, strict=strict_flag)
        modes[uid] = dict(_get(res, "modes"))
        msgs = list(_get(res, "errors")) + list(
            dialect.validate_physical(_get(node, "physical").get(phys_key, {})))
        errors.extend("%s: %s" % (uid, m) for m in msgs)
    if errors:
        raise PlanError(errors)

    dialect.bind(manifest)

    # R-PLAN-002: diff
    cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    all_changes = list(_get(cs, "changes"))
    warnings = list(_get(cs, "warnings"))
    unmanaged = list(_get(cs, "unmanaged"))
    planner_warnings = []

    # R-PLAN-006: selection
    if select is None:
        changes = all_changes
        planned = entities
    else:
        sel = set(select)
        changes = [c for c in all_changes
                   if _get(c, "kind") != "drop_table" and _get(c, "unique_id") in sel]
        if any(_get(c, "kind") == "drop_table" for c in all_changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        planned = [u for u in entities if u in sel]

    order = list(dg.deploy_order(manifest))
    ord_ix = {u: i for i, u in enumerate(order)}

    cat_nodes = _get(catalog, "nodes")
    by_rk = {str(mt.relation_key(n)).lower(): n for n in cat_nodes.values()}

    create_changes = {_get(c, "unique_id"): c for c in changes
                      if _get(c, "kind") == "create_table"}
    created_order = sorted(create_changes, key=lambda u: ord_ix[u])
    dropped = [c for c in changes if _get(c, "kind") == "drop_table"]
    cyc_children = {_cycle_child(x) for x in dg.cyclic_foreign_keys(manifest)} \
        & set(create_changes)

    groups = {}
    for i, ch in enumerate(changes):
        if _get(ch, "kind") in ("create_table", "drop_table"):
            continue
        groups.setdefault(_get(ch, "unique_id"), []).append((i, ch))

    def constraints(desired):
        pk = _get(desired, "primary_key")
        return ([pk] if pk is not None else []) + list(_get(desired, "unique_keys")) \
            + list(_get(desired, "foreign_keys")) + list(_get(desired, "checks")) \
            + list(dialect.accepted_value_checks(desired))

    def render(ch, desired, cat):
        kind = _get(ch, "kind")
        d = _get(ch, "detail")
        col_name = _get(ch, "column")
        if kind == "rename_table":
            return dialect.rename_table(cat, _get(d, "to"))
        if kind == "rename_column":
            return dialect.rename_column(desired, _get(d, "from"), _get(d, "to"))
        if kind == "drop_column":
            return dialect.drop_column(desired, col_name)
        if kind == "drop_constraint":
            return dialect.drop_constraint(cat, _get(ch, "constraint_kind"), _get(d, "name"))
        if kind == "drop_index":
            return dialect.drop_index(desired, _get(d, "name"))
        if kind == "add_index":
            return dialect.create_index(
                desired, _find(_get(desired, "indexes"), _get(ch, "constraint")))
        if kind == "add_constraint":
            k = _find(constraints(desired), _get(ch, "constraint"))
            return dialect.add_constraint(desired, _get(ch, "constraint_kind"), k,
                                          _get(d, "mode"))
        if kind == "alter_table_comment":
            return dialect.comment_table(desired)
        if kind in ("grant", "revoke"):
            g = mt.Grant(privilege=_get(d, "privilege"), to=[_get(d, "role")])
            return getattr(dialect, kind)(desired, g)
        col = _find(_get(desired, "columns"), col_name)
        if kind == "add_column":
            return dialect.add_column(desired, col)
        if kind == "alter_column_type":
            cat_cols = _get(cat, "columns")
            old = _find(cat_cols, col_name) or _find(cat_cols, _get(col, "renamed_from"))
            return dialect.alter_column_type(desired, col, old=old)
        if kind == "alter_column_nullable":
            return dialect.alter_column_nullable(desired, col)
        if kind == "alter_column_default":
            return dialect.alter_column_default(desired, col)
        return dialect.comment_column(desired, col)

    # Pass 1: render existing tables' changes, falling back to rebuilds.
    rendered = {}
    rebuilt = {}
    blocked = {}
    for uid in sorted(groups, key=lambda u: ord_ix[u]):
        group = groups[uid]
        desired = nodes[uid]
        if uid in create_changes:
            for i, ch in group:
                if _get(ch, "kind") not in _CREATED_SKIP:
                    rendered[i] = render(ch, desired, None)
            continue
        cat = _catalog_node(by_rk, mt, desired, group)
        rk = _get(group[0][1], "relation_key")
        blocking = bool(_get(caps, "index_blocks_alter")) and any(
            _get(ch, "kind") in _BLOCKING for _, ch in group)
        kind = None
        try:
            out = {}
            for i, ch in group:
                kind = _get(ch, "kind")
                if blocking and kind in ("add_index", "drop_index"):
                    continue
                out[i] = render(ch, desired, cat)
            if blocking:
                kind = "drop_index"
                drops = [("drop index %s on %s" % (_get(ix, "name"), rk),
                          dialect.drop_index(cat, _get(ix, "name")))
                         for ix in _get(cat, "indexes")]
                kind = "add_index"
                creates = [("create index %s on %s" % (_get(ix, "name"), rk),
                            dialect.create_index(desired, ix))
                           for ix in _get(desired, "indexes")]
                blocked[uid] = {"rk": rk, "drops": drops, "creates": creates}
            rendered.update(out)
        except unsupported:
            reason = "%s not supported on %s" % (kind, dname)
            try:
                fk_drops = [("drop foreign key %s on %s" % (_get(fk, "name"), rk),
                             dialect.drop_constraint(cat, "foreign_key", _get(fk, "name")))
                            for fk in _get(cat, "foreign_keys")]
                stmts = dialect.rebuild_table(cat, desired, modes[uid])
            except unsupported as exc:
                raise PlanError(["%s: cannot rebuild %s on %s: %s" % (uid, rk, dname, exc)])
            rebuilt[uid] = {"rk": rk, "reason": reason, "fk_drops": fk_drops,
                            "stmts": stmts}
            planner_warnings.append("rebuilding %s: %s" % (rk, reason))

    # Pass 2: emit steps in phase order.
    steps = []

    def add(phase, kind, cls, uid, rk, stmts, desc):
        for s in stmts:
            steps.append(PlanStep(index=len(steps) + 1, phase=phase, kind=kind,
                                  classification=cls, unique_id=uid, relation_key=rk,
                                  sql=s, description=desc))

    def add_change(phase, ch, stmts, desc=None):
        add(phase, _get(ch, "kind"), _get(ch, "classification"), _get(ch, "unique_id"),
            _get(ch, "relation_key"), stmts,
            _get(ch, "message") if desc is None else desc)

    def diff_phase(phase, pred, key=None):
        for i in sorted((i for i in rendered if pred(changes[i])), key=key):
            add_change(phase, changes[i], rendered[i])

    def kind_is(*kinds):
        return lambda c: _get(c, "kind") in kinds

    def constraint_is(kind, test):
        return lambda c: _get(c, "kind") == kind and test(_get(c, "constraint_kind"))

    # create_schema
    schemas = sorted({(_get(nodes[u], "database") or "", _get(nodes[u], "schema"))
                      for u in create_changes})
    for db, schema in schemas:
        key = "%s.%s" % (db, schema) if db else schema
        add("create_schema", "create_schema", "additive", None, key,
            dialect.create_schema(schema, database=db or None), "create schema %s" % key)

    # drop_constraint
    diff_phase("drop_constraint", constraint_is("drop_constraint", lambda k: k == "foreign_key"))
    for ch in dropped:
        cat = cat_nodes[_get(ch, "unique_id")]
        for fk in _get(cat, "foreign_keys"):
            name = _get(fk, "name")
            add_change("drop_constraint", ch, dialect.drop_constraint(cat, "foreign_key", name),
                       "drop foreign key %s on %s" % (name, _get(ch, "relation_key")))
    for uid, rb in rebuilt.items():
        for desc, stmts in rb["fk_drops"]:
            add("drop_constraint", "rebuild_table", "destructive", uid, rb["rk"], stmts, desc)
    for uid, bl in blocked.items():
        for desc, stmts in bl["drops"]:
            add("drop_constraint", "drop_index", "safe", uid, bl["rk"], stmts, desc)
    diff_phase("drop_constraint", constraint_is("drop_constraint", lambda k: k != "foreign_key"))

    # rename
    diff_phase("rename", kind_is("rename_table"))
    diff_phase("rename", kind_is("rename_column"))

    # create_table
    for uid in created_order:
        add_change("create_table", create_changes[uid],
                   dialect.create_table(nodes[uid], modes[uid],
                                        foreign_keys=uid not in cyc_children))

    # alter_column
    diff_phase("alter_column", kind_is(*_ALTER_COLUMN),
               key=lambda i: (ord_ix[_get(changes[i], "unique_id")], i))

    # rebuild
    for uid, rb in rebuilt.items():
        add("rebuild", "rebuild_table", "destructive", uid, rb["rk"], rb["stmts"],
            "rebuild table %s (%s)" % (rb["rk"], rb["reason"]))

    # add_constraint
    diff_phase("add_constraint",
               constraint_is("add_constraint", lambda k: k not in ("check", "foreign_key")))
    diff_phase("add_constraint", constraint_is("add_constraint", lambda k: k == "check"))
    diff_phase("add_constraint", constraint_is("add_constraint", lambda k: k == "foreign_key"))
    for uid in created_order:
        if uid not in cyc_children:
            continue
        desired = nodes[uid]
        ch = create_changes[uid]
        for fk in _get(desired, "foreign_keys"):
            name = _get(fk, "name")
            mode = modes[uid].get(name)
            if mode not in _DECLARED:
                continue
            try:
                stmts = dialect.add_constraint(desired, "foreign_key", fk, mode)
            except unsupported:
                raise PlanError(["%s: foreign key cycle cannot be declared on %s; "
                                 "set enforcement: test" % (name, dname)])
            add_change("add_constraint", ch, stmts, "add foreign key %s on %s"
                       % (name, _get(ch, "relation_key")))

    # index
    diff_phase("index", kind_is("add_index"))
    for uid, bl in blocked.items():
        for desc, stmts in bl["creates"]:
            add("index", "add_index", "safe", uid, bl["rk"], stmts, desc)

    # metadata
    diff_phase("metadata", kind_is("alter_table_comment", "alter_column_comment"))
    diff_phase("metadata", kind_is("grant"))
    diff_phase("metadata", kind_is("revoke"))

    # drop
    diff_phase("drop", kind_is("drop_index"))
    diff_phase("drop", kind_is("drop_column"))
    for ch in dropped:
        add_change("drop", ch, dialect.drop_table(cat_nodes[_get(ch, "unique_id")]))

    # R-PLAN-007
    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for c in changes:
        if _get(c, "unique_id") not in rebuilt:
            summary[_get(c, "classification")] += 1
    summary["destructive"] += len(rebuilt)

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_get(manifest, "project_name"),
        target_name=_get(manifest, "target_name"),
        adapter_type=_get(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=summary["destructive"] > 0,
        enforcement={u: modes[u] for u in planned},
        warnings=warnings + planner_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------- I/O

def plan_to_dict(p):
    return dataclasses.asdict(p)


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w", encoding="utf-8") as f:
        f.write(render_sql(p))


def read_plan(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        raise PlanError(["plan file not found: %s" % path])
    version = d["metadata"].get("dmt_schema_version")
    if version != _SCHEMA_VERSION:
        raise PlanError(["%s: unsupported dmt_schema_version %r" % (path, version)])
    values = {f.name: d[f.name] for f in dataclasses.fields(Plan)}
    values["steps"] = [PlanStep(**s) for s in d["steps"]]
    return Plan(**values)


def render_sql(p):
    s = p.summary
    blocks = ["-- [%d] %s: %s\n%s;" % (st.index, st.classification, st.description, st.sql)
              for st in p.steps]
    lines = [
        "-- dmt plan for %s on %s (%s)" % (p.project_name, p.target_name, p.adapter_type),
        "-- %d additive, %d safe, %d destructive"
        % (s["additive"], s["safe"], s["destructive"]),
        "",
        "\n\n".join(blocks) if blocks else "-- no changes",
    ]
    return "\n".join(lines) + "\n"
