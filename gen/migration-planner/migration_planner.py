"""Migration planner: turns a manifest/catalog diff into an ordered, dialect-rendered plan."""

import copy
import dataclasses
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Optional


# --------------------------------------------------------------------------- #
# Dependency loading
# --------------------------------------------------------------------------- #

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
        search = [os.path.join(base, name)]
    current = sys.modules.get(name)
    current_file = getattr(current, "__file__", None) if current is not None else None
    if current_file and os.path.realpath(current_file) == os.path.realpath(path):
        return current
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _unsupported(exc):
    return any(c.__name__ == "UnsupportedOperation" for c in type(exc).__mro__)


# --------------------------------------------------------------------------- #
# Public types
# --------------------------------------------------------------------------- #

class PlanError(Exception):
    def __init__(self, messages):
        self.messages = list(messages)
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
    reasons: list = field(default_factory=list)


@dataclass
class Plan:
    metadata: dict = field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    steps: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    has_destructive: bool = False
    enforcement: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)


@dataclass
class StepGroup:
    first: int
    last: int
    label: str
    kind: Any
    classification: Any
    unique_id: Any
    description: Any
    steps: list = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_PHASES = ["create_schema", "drop_constraint", "rename", "create_table", "alter_column",
           "rebuild", "add_constraint", "index", "metadata", "drop", "validate"]
_RANK = {p: i for i, p in enumerate(_PHASES)}
_BLOCKING = {"rename_table", "rename_column", "drop_column", "alter_column_type",
             "alter_column_nullable"}
_CHANGE_FIELDS = ("kind", "unique_id", "relation_key", "classification", "column",
                  "constraint", "constraint_kind", "detail", "message")
_REASON_FIELDS = ("kind", "column", "constraint", "constraint_kind", "detail", "message")


def _change(c):
    d = {f: _g(c, f) for f in _CHANGE_FIELDS}
    d["detail"] = dict(d["detail"] or {})
    return d


def _reason(ch):
    return {k: copy.deepcopy(ch[k]) for k in _REASON_FIELDS}


def _lower(value):
    return str(value or "").lower()


def _find_named(items, name):
    for item in items or []:
        if _lower(_g(item, "name")) == _lower(name):
            return item
    return None


def _cyclic_key(item):
    if isinstance(item, (tuple, list)):
        return item[0], item[1]
    uid = _g(item, "unique_id") or _g(item, "child")
    name = _g(item, "name") or _g(item, "foreign_key")
    if not isinstance(name, str):
        name = _g(name, "name")
    return uid, name


def _safe_rebuild(chs, desired):
    widened = {_lower(c["detail"].get("widens")) for c in chs
               if c["kind"] == "add_constraint" and c["detail"].get("widens")}
    trigger = False
    for c in chs:
        kind = c["kind"]
        detail = c["detail"]
        if kind == "add_constraint" and detail.get("widens"):
            trigger = True
            continue
        if kind == "add_column":
            col = _find_named(_g(desired, "columns"), c["column"])
            if col is not None and _g(col, "identity"):
                trigger = True
                continue
            if not detail.get("requires_empty_table"):
                continue
            return False
        if kind == "drop_constraint" and _lower(detail.get("name")) in widened:
            continue
        if kind in ("alter_table_comment", "alter_column_comment"):
            continue
        return False
    return trigger


class _Failure(Exception):
    def __init__(self, kind):
        super().__init__(kind)
        self.kind = kind


def _attempt(kind, fn):
    try:
        return fn()
    except Exception as exc:
        if _unsupported(exc):
            raise _Failure(kind) from exc
        raise


# --------------------------------------------------------------------------- #
# Planner
# --------------------------------------------------------------------------- #

class _Planner:
    def __init__(self, manifest, catalog, dialect, modes, changes, mt, dg):
        self.dialect = dialect
        self.caps = dialect.capabilities
        self.dname = _g(self.caps, "dialect")
        self.mt = mt
        self.modes = modes
        self.changes = changes
        self.nodes = _g(manifest, "nodes") or {}
        self.cat_nodes = _g(catalog, "nodes") or {}
        self.cat_by_key = {}
        for cn in self.cat_nodes.values():
            self.cat_by_key.setdefault(_lower(mt.relation_key(cn)), cn)
        self.pos = {uid: i for i, uid in enumerate(dg.deploy_order(manifest) or [])}
        self.cyclic = [_cyclic_key(x) for x in dg.cyclic_foreign_keys(manifest) or []]
        self.items = []
        self.errors = []
        self.warnings = []
        self.seq = 0
        self.created = set()
        self.added_index_keys = set()
        defaults = _g(manifest, "defaults") or {}
        deferred = defaults.get("constraint_validation", "immediate") == "deferred"
        not_valid = bool(_g(self.caps, "not_valid"))
        self.defer = deferred and not_valid
        if deferred and not not_valid:
            self.warnings.append(
                "constraint_validation: deferred is not supported on %s; "
                "constraints are checked when they are added" % self.dname)

    # -- items ------------------------------------------------------------- #

    def _pos_of(self, uid):
        return self.pos.get(uid, len(self.pos))

    def _item(self, phase, sub, key, kind, classification, uid, rk, sqls, description,
              reasons, **extra):
        self.seq += 1
        it = {"phase": phase, "rank": (_RANK[phase], sub, key), "seq": self.seq,
              "kind": kind, "classification": classification, "unique_id": uid,
              "relation_key": rk, "sqls": list(sqls or []), "description": description,
              "reasons": reasons}
        it.update(extra)
        return it

    def _ci(self, ch, phase, sub, key, sqls, **extra):
        return self._item(phase, sub, key, ch["kind"], ch["classification"], ch["unique_id"],
                          ch["relation_key"], sqls, ch["message"], [_reason(ch)], **extra)

    # -- lookups ----------------------------------------------------------- #

    def _cat_node(self, desired, chs):
        name = _g(desired, "name")
        for ch in chs:
            if ch["kind"] == "rename_table":
                name = ch["detail"].get("from")
        probe = copy.copy(desired)
        probe.name = name
        return self.cat_by_key.get(_lower(self.mt.relation_key(probe)))

    def _constraint(self, node, kind, name):
        if kind == "primary_key":
            return _g(node, "primary_key")
        pool = {"unique": _g(node, "unique_keys"), "foreign_key": _g(node, "foreign_keys")}.get(kind)
        if pool is None:
            pool = list(_g(node, "checks") or []) + list(self.dialect.accepted_value_checks(node) or [])
        return _find_named(pool, name)

    def _old_column(self, ctx, col):
        name = _g(col, "name")
        renamed = any(c["kind"] == "rename_column" and _lower(c["detail"].get("to")) == _lower(name)
                      for c in ctx["chs"])
        if renamed:
            name = _g(col, "renamed_from")
        return _find_named(_g(ctx["cat"], "columns"), name)

    # -- rendering ------------------------------------------------------------ #

    def _render(self, ch, ctx):
        D = self.dialect
        k = ch["kind"]
        d = ch["detail"]
        uid = ch["unique_id"]
        desired = ctx["desired"]
        cat = ctx["cat"]
        modes = self.modes.get(uid, {})
        pos = self._pos_of(uid)
        if k == "create_table":
            fks = uid not in {u for u, _ in self.cyclic}
            return [self._ci(ch, "create_table", 0, pos,
                             D.create_table(desired, modes, foreign_keys=fks))]
        if k == "drop_table":
            return [self._ci(ch, "drop", 2, 0, D.drop_table(cat))]
        if k == "rename_table":
            return [self._ci(ch, "rename", 0, 0, D.rename_table(cat, d.get("to")))]
        if k == "rename_column":
            return [self._ci(ch, "rename", 1, 0,
                             D.rename_column(desired, d.get("from"), d.get("to")))]
        if k == "rebuild_table":
            return [self._ci(ch, "rebuild", 0, pos,
                             D.rebuild_table(ctx["rebuild_old"], desired, modes))]
        if k == "drop_column":
            return [self._ci(ch, "drop", 1, 0, D.drop_column(desired, ch["column"]))]
        if k == "drop_constraint":
            sub = 0 if ch["constraint_kind"] == "foreign_key" else 1
            return [self._ci(ch, "drop_constraint", sub, 0,
                             D.drop_constraint(cat, ch["constraint_kind"], d.get("name")))]
        if k == "add_constraint":
            return self._add_constraint(ch, ctx)
        if k == "validate_constraint":
            return [self._ci(ch, "validate", 0, 0,
                             D.validate_constraint(desired, ch["constraint_kind"], d.get("name")),
                             val_name=d.get("name"))]
        if k == "alter_table_comment":
            return [self._ci(ch, "metadata", 0, 0, D.comment_table(desired))]
        if k in ("grant", "revoke"):
            g = self.mt.Grant(privilege=d.get("privilege"), to=[d.get("role")])
            sub = 1 if k == "grant" else 2
            return [self._ci(ch, "metadata", sub, 0, getattr(D, k)(desired, g))]
        if k == "add_index":
            idx = _find_named(_g(desired, "indexes"), ch["constraint"])
            return [self._ci(ch, "index", 0, 0, D.create_index(desired, idx))]
        if k == "drop_index":
            name = d.get("name")
            schema = _g(cat if cat is not None else desired, "schema")
            if (_lower(schema), _lower(name)) in self.added_index_keys:
                return [self._ci(ch, "drop_constraint", 2, 0, D.drop_index(cat, name))]
            return [self._ci(ch, "drop", 0, 0, D.drop_index(desired, name))]
        col = _find_named(_g(desired, "columns"), ch["column"])
        if k == "add_column":
            sqls = D.add_column(desired, col)
        elif k == "alter_column_type":
            sqls = D.alter_column_type(desired, col, old=self._old_column(ctx, col))
        elif k == "alter_column_nullable":
            sqls = D.alter_column_nullable(desired, col)
        elif k == "alter_column_default":
            sqls = D.alter_column_default(desired, col)
        else:
            return [self._ci(ch, "metadata", 0, 0, D.comment_column(desired, col))]
        return [self._ci(ch, "alter_column", 0, pos, sqls)]

    def _add_constraint(self, ch, ctx):
        D = self.dialect
        uid = ch["unique_id"]
        kind = ch["constraint_kind"]
        name = ch["constraint"]
        desired = ctx["desired"]
        k = self._constraint(desired, kind, name)
        mode = self.modes.get(uid, {}).get(name, ch["detail"].get("mode"))
        sub = {"primary_key": 0, "unique": 0, "check": 1}.get(kind, 2)
        extra = {}
        if ctx["existing"]:
            extra["warn"] = (desired, kind, k, mode)
        if self.defer and ctx["existing"] and kind in ("check", "foreign_key") and mode == "native":
            sqls = D.add_constraint(desired, kind, k, mode, not_valid=True)
            main = self._ci(ch, "add_constraint", sub, 0, sqls, **extra)
            new = self.mt.relation_key(desired)
            val = self._item("validate", 0, 0, "validate_constraint", "safe", uid, new,
                             D.validate_constraint(desired, kind, name),
                             "validate %s %s on %s" % (kind, name, new), [], val_name=name)
            return [main, val]
        return [self._ci(ch, "add_constraint", sub, 0, D.add_constraint(desired, kind, k, mode), **extra)]

    def _fk_drops(self, uid, cat):
        items = []
        old = self.mt.relation_key(cat)
        for fk in _g(cat, "foreign_keys") or []:
            name = _g(fk, "name")
            sqls = self.dialect.drop_constraint(cat, "foreign_key", name)
            items.append(self._item("drop_constraint", 0, 0, "drop_constraint", "safe", uid, old,
                                    sqls, "drop foreign_key %s on %s" % (name, old), []))
        return items

    def _index_cycle(self, uid, desired, cat):
        items = []
        old = self.mt.relation_key(cat)
        new = self.mt.relation_key(desired)
        for idx in _g(cat, "indexes") or []:
            name = _g(idx, "name")
            items.append(self._item("drop_constraint", 2, 0, "drop_index", "safe", uid, old,
                                    self.dialect.drop_index(cat, name),
                                    "drop index %s on %s" % (name, old), []))
        for idx in _g(desired, "indexes") or []:
            name = _g(idx, "name")
            items.append(self._item("index", 0, 0, "add_index", "safe", uid, new,
                                    self.dialect.create_index(desired, idx),
                                    "create index %s on %s" % (name, new), []))
        return items

    # -- tables ------------------------------------------------------------- #

    def _created(self, uid, chs):
        desired = self.nodes[uid]
        ctx = {"desired": desired, "cat": None, "existing": False, "rebuild_old": None, "chs": chs}
        try:
            items = []
            for ch in chs:
                items += self._render(ch, ctx)
            self.items += items
        except Exception as exc:
            if not _unsupported(exc):
                raise
            self.errors.append("%s: %s" % (chs[0]["relation_key"], exc))
        cyclic_names = {_lower(n) for u, n in self.cyclic if u == uid}
        if not cyclic_names:
            return
        new = self.mt.relation_key(desired)
        pos = self._pos_of(uid)
        for fk in _g(desired, "foreign_keys") or []:
            name = _g(fk, "name")
            mode = self.modes.get(uid, {}).get(name)
            if mode not in ("native", "informational"):
                continue
            try:
                sqls = self.dialect.add_constraint(desired, "foreign_key", fk, mode)
            except Exception as exc:
                if not _unsupported(exc):
                    raise
                self.errors.append("%s: foreign key cycle cannot be declared on %s; "
                                   "set enforcement: test" % (name, self.dname))
                continue
            self.items.append(self._item("add_constraint", 3, pos, "add_constraint", "additive",
                                         uid, new, sqls, "add foreign_key %s on %s" % (name, new), []))

    def _dropped(self, uid, chs):
        cat = self.cat_nodes.get(uid)
        ctx = {"desired": None, "cat": cat, "existing": False, "rebuild_old": None, "chs": chs}
        try:
            items = self._fk_drops(uid, cat)
            for ch in chs:
                items += self._render(ch, ctx)
            self.items += items
        except Exception as exc:
            if not _unsupported(exc):
                raise
            self.errors.append("%s: %s" % (chs[0]["relation_key"], exc))

    def _existing(self, uid, chs):
        desired = self.nodes[uid]
        cat = self._cat_node(desired, chs)
        kinds = {c["kind"] for c in chs}
        rebuilt = "rebuild_table" in kinds
        rebuild_old = cat
        if rebuilt and "rename_table" in kinds:
            rename = [c for c in chs if c["kind"] == "rename_table"][0]
            rebuild_old = copy.copy(cat)
            rebuild_old.name = rename["detail"].get("to")
        blocks = bool(_g(self.caps, "index_blocks_alter")) and not rebuilt and bool(kinds & _BLOCKING)
        ctx = {"desired": desired, "cat": cat, "existing": not rebuilt,
               "rebuild_old": rebuild_old, "chs": chs}
        items = []
        try:
            for ch in chs:
                if blocks and ch["kind"] in ("add_index", "drop_index"):
                    continue
                items += _attempt(ch["kind"], lambda: self._render(ch, ctx))
            if rebuilt:
                items += _attempt("drop_constraint", lambda: self._fk_drops(uid, cat))
            if blocks:
                items += _attempt("drop_index", lambda: self._index_cycle(uid, desired, cat))
        except _Failure as failure:
            self._rebuild(uid, chs, desired, cat, failure.kind)
            return
        self.items += items

    def _rebuild(self, uid, chs, desired, cat, failed_kind):
        reason = "%s not supported on %s" % (failed_kind, self.dname)
        rk = self.mt.relation_key(desired)
        classification = "safe" if _safe_rebuild(chs, desired) else "destructive"
        message = "rebuild %s: %s (%s)" % (rk, reason, "; ".join(c["message"] for c in chs))
        try:
            items = self._fk_drops(uid, cat)
            sqls = self.dialect.rebuild_table(cat, desired, self.modes.get(uid, {}))
        except Exception as exc:
            if not _unsupported(exc):
                raise
            self.errors.append("%s: cannot rebuild on %s: %s" % (rk, self.dname, exc))
            return
        items.append(self._item("rebuild", 0, self._pos_of(uid), "rebuild_table", classification,
                                uid, rk, sqls, message, [_reason(c) for c in chs]))
        self.warnings.append("rebuilding %s: %s" % (rk, reason))
        self.items += items

    # -- driver ------------------------------------------------------------- #

    def run(self):
        by_uid = {}
        for ch in self.changes:
            by_uid.setdefault(ch["unique_id"], []).append(ch)
            if ch["kind"] == "create_table":
                self.created.add(ch["unique_id"])
            if ch["kind"] == "add_index":
                node = self.nodes[ch["unique_id"]]
                self.added_index_keys.add((_lower(_g(node, "schema")), _lower(ch["constraint"])))

        schemas = {}
        for uid in self.created:
            node = self.nodes[uid]
            db = _g(node, "database")
            sc = _g(node, "schema")
            schemas[(db or "", sc or "")] = (db, sc)
        for key in sorted(schemas):
            db, sc = schemas[key]
            rk = "%s.%s" % (db, sc) if db else sc
            self.items.append(self._item("create_schema", 0, 0, "create_schema", "additive", None,
                                         rk, self.dialect.create_schema(sc, db),
                                         "create schema %s" % rk, []))

        for uid, chs in by_uid.items():
            kinds = {c["kind"] for c in chs}
            if "create_table" in kinds:
                self._created(uid, chs)
            elif "drop_table" in kinds:
                self._dropped(uid, chs)
            else:
                self._existing(uid, chs)

        if self.errors:
            raise PlanError(self.errors)

        main = sorted([it for it in self.items if it["phase"] != "validate"],
                      key=lambda it: (it["rank"], it["seq"]))
        first_ac = {}
        for i, it in enumerate(main):
            if it["phase"] == "add_constraint":
                first_ac.setdefault(it["unique_id"], i)
        validate = sorted([it for it in self.items if it["phase"] == "validate"],
                          key=lambda it: (first_ac.get(it["unique_id"],
                                                       len(main) + self._pos_of(it["unique_id"])),
                                          str(it["val_name"]), it["seq"]))
        ordered = main + validate

        for it in ordered:
            if "warn" in it:
                msg = self.dialect.add_constraint_warning(*it["warn"])
                if msg:
                    self.warnings.append(msg)
        return ordered


# --------------------------------------------------------------------------- #
# Public functions
# --------------------------------------------------------------------------- #

def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    de = _load(repo_root, "diff-engine", "diff_engine")

    dialect.bind(manifest)
    caps = dialect.capabilities
    defaults = _g(manifest, "defaults") or {}
    strict_eff = bool(strict or defaults.get("strict_constraints", False))
    physical_key = getattr(dialect, "variant", None) or dialect.name

    modes = {}
    errors = []
    for uid, node in (_g(manifest, "nodes") or {}).items():
        if _g(node, "resource_type") != "entity":
            continue
        res = dc.resolve_enforcement(node, caps, strict=strict_eff)
        modes[uid] = dict(_g(res, "modes") or {})
        for err in _g(res, "errors") or []:
            errors.append("%s: %s" % (uid, err))
        options = (_g(node, "physical") or {}).get(physical_key, {})
        for msg in dialect.validate_physical(options) or []:
            errors.append("%s: %s" % (uid, msg))
    if errors:
        raise PlanError(errors)

    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except Exception as exc:
        if not _unsupported(exc):
            raise
        raise PlanError([str(exc)])

    changes = [_change(c) for c in _g(cs, "changes") or []]
    select_warnings = []
    if select is not None:
        selected = set(select)
        if any(c["kind"] == "drop_table" for c in changes):
            select_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in selected]

    planner = _Planner(manifest, catalog, dialect, modes, changes, mt, dg)
    planner.warnings = select_warnings + planner.warnings
    ordered = planner.run()

    steps = []
    for it in ordered:
        for sql in it["sqls"]:
            steps.append(PlanStep(index=len(steps) + 1, phase=it["phase"], kind=it["kind"],
                                  classification=it["classification"], unique_id=it["unique_id"],
                                  relation_key=it["relation_key"], sql=sql,
                                  description=it["description"],
                                  reasons=copy.deepcopy(it["reasons"])))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for group in group_steps(steps):
        summary[group.classification] += 1

    if select is not None:
        enforcement = {uid: m for uid, m in modes.items() if uid in set(select)}
    else:
        enforcement = dict(modes)

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_g(manifest, "project_name"),
        target_name=_g(manifest, "target_name"),
        adapter_type=_g(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(it["classification"] == "destructive" for it in ordered),
        enforcement=enforcement,
        warnings=list(_g(cs, "warnings") or []) + planner.warnings,
        unmanaged=list(_g(cs, "unmanaged") or []),
    )


def group_steps(steps):
    runs = []
    for step in steps:
        key = (_g(step, "description"), _g(step, "kind"), _g(step, "classification"),
               _g(step, "unique_id"))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(step)
        else:
            runs.append((key, [step]))
    groups = []
    for key, run in runs:
        first = _g(run[0], "index")
        last = _g(run[-1], "index")
        label = "[%s]" % first if len(run) == 1 else "[%s-%s]" % (first, last)
        groups.append(StepGroup(first=first, last=last, label=label, kind=key[1],
                                classification=key[2], unique_id=key[3], description=key[0],
                                steps=run))
    return groups


def plan_to_dict(p):
    return dataclasses.asdict(p)


def render_sql(p):
    s = p.summary
    header = [
        "-- dmt plan for %s on %s (%s)" % (p.project_name, p.target_name, p.adapter_type),
        "-- %s additive, %s safe, %s destructive" % (s["additive"], s["safe"], s["destructive"]),
    ]
    groups = group_steps(p.steps)
    if not groups:
        return "\n".join(header + ["-- no changes"]) + "\n"
    blocks = ["\n".join(header)]
    for g in groups:
        lines = ["-- %s %s: %s" % (g.label, g.classification, g.description)]
        for st in g.steps:
            lines.append("%s;" % _g(st, "sql"))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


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
    metadata = data.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise PlanError(["unsupported dmt_schema_version %r in %s" % (version, path)])
    steps = [PlanStep(index=s.get("index"), phase=s.get("phase"), kind=s.get("kind"),
                      classification=s.get("classification"), unique_id=s.get("unique_id"),
                      relation_key=s.get("relation_key"), sql=s.get("sql"),
                      description=s.get("description"), reasons=list(s.get("reasons") or []))
             for s in data.get("steps") or []]
    return Plan(metadata=metadata, project_name=data.get("project_name"),
                target_name=data.get("target_name"), adapter_type=data.get("adapter_type"),
                steps=steps, summary=dict(data.get("summary") or {}),
                has_destructive=bool(data.get("has_destructive")),
                enforcement=dict(data.get("enforcement") or {}),
                warnings=list(data.get("warnings") or []),
                unmanaged=list(data.get("unmanaged") or []))
