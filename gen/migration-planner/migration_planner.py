"""Migration planner: turns the differences between a manifest and a
target's catalog into an ordered, dialect-rendered deployment plan."""

import copy
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, field

PHASES = [
    "create_extension",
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
_PHASE_POS = {p: i for i, p in enumerate(PHASES)}

_BLOCKING = ("rename_table", "rename_column", "drop_column",
             "alter_column_type", "alter_column_nullable")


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
    reasons: list = field(default_factory=list)
    can_be_refused: bool = False


@dataclass
class StepGroup:
    first: int = 0
    last: int = 0
    label: str = None
    kind: str = None
    classification: str = None
    unique_id: str = None
    description: str = None
    steps: list = field(default_factory=list)


@dataclass
class Plan:
    metadata: dict = field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    steps: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    has_destructive: bool = False
    enforcement: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    unmanaged: list = field(default_factory=list)


# --------------------------------------------------------------- helpers

def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _find(items, name):
    if name is None:
        return None
    low = name.lower()
    for it in items or []:
        n = _g(it, "name")
        if n is not None and n.lower() == low:
            return it
    return None


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(repo_root, slug, name):
    d = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not d or not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    f = os.path.join(d, name + ".py")
    search = None
    if not os.path.isfile(f):
        f = os.path.join(d, name, "__init__.py")
        search = [os.path.dirname(f)]
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None) and \
            os.path.realpath(existing.__file__) == os.path.realpath(f):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, f, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _child_of(item):
    if isinstance(item, (tuple, list)):
        return item[0]
    return _g(item, "unique_id") or _g(item, "child")


def _reason(c):
    return {
        "kind": c["kind"],
        "column": c["column"],
        "constraint": c["constraint"],
        "constraint_kind": c["constraint_kind"],
        "detail": copy.deepcopy(c["detail"]),
        "message": c["message"],
    }


# --------------------------------------------------------------- planner

class _Planner:
    def __init__(self, repo_root):
        self.mt = _load(repo_root, "manifest-types", "manifest_types")
        self.dc = _load(repo_root, "dialect-core", "dialect_core")
        self.dg = _load(repo_root, "dependency-graph", "dependency_graph")
        self.de = _load(repo_root, "diff-engine", "diff_engine")
        self.UO = self.dc.UnsupportedOperation
        self.repo_root = repo_root
        self.warnings = []
        self.errors = []

    # ---- small accessors
    def rk(self, node):
        return self.mt.relation_key(node)

    def _pos(self, uid):
        return self.pos.get(uid, len(self.pos))

    def _lookup(self, key):
        n = self.by_rk.get(key)
        if n is None:
            n = self.by_rk_ci.get(key.lower())
        return n

    def _catalog_node(self, desired):
        n = self._lookup(self.rk(desired))
        if n is None and _g(desired, "renamed_from"):
            tmp = copy.copy(desired)
            _set(tmp, "name", _g(desired, "renamed_from"))
            n = self._lookup(self.rk(tmp))
        return n

    def _schema_exists(self, schema):
        return (self.is_pg and self.schemas is not None
                and self.d.stored_name(schema) in self.schemas)

    def _item(self, c, phase, sub, key, sqls, refusable=False, **extra):
        it = {"phase": phase, "sub": sub, "key": key, "kind": c["kind"],
              "classification": c["classification"],
              "unique_id": c["unique_id"], "relation_key": c["relation_key"],
              "description": c["message"], "reasons": [c],
              "sqls": list(sqls), "can_be_refused": refusable}
        it.update(extra)
        return it

    def _pitem(self, phase, sub, key, sqls, kind, cls, uid, rk, desc,
               refusable=False, **extra):
        it = {"phase": phase, "sub": sub, "key": key, "kind": kind,
              "classification": cls, "unique_id": uid, "relation_key": rk,
              "description": desc, "reasons": [], "sqls": list(sqls),
              "can_be_refused": refusable}
        it.update(extra)
        return it

    # ---- run
    def run(self, manifest, catalog, dialect, previous, select, strict):
        dc, mt = self.dc, self.mt
        try:
            aligned = dc.align_names(manifest, catalog, dialect)
        except ValueError as e:
            raise PlanError([str(e)])
        manifest, dialect = aligned[0], aligned[1]
        manifest = copy.deepcopy(manifest)
        self.m = manifest
        self.d = dialect
        self.cap = _g(dialect, "capabilities")
        self.dname = _g(dialect, "name")
        self.nodes = _g(manifest, "nodes") or {}
        self.catalog_all = _g(catalog, "nodes") or {}

        clashes = []
        kept = {}
        for uid, n in self.catalog_all.items():
            if (_g(n, "meta") or {}).get("case_clash"):
                parts = ([_g(n, "database")] if _g(n, "database") else []) + \
                    [_g(n, "schema"), _g(n, "name")]
                clashes.append(".".join(parts))
            else:
                kept[uid] = n
        diff_catalog = copy.copy(catalog)
        _set(diff_catalog, "nodes", kept)
        self.cat_nodes = kept
        self.by_rk = {}
        self.by_rk_ci = {}
        for n in kept.values():
            key = self.rk(n)
            self.by_rk.setdefault(key, n)
            self.by_rk_ci.setdefault(key.lower(), n)

        # ---- platform extensions and index options
        self.is_pg = self.dname == "postgres"
        mplat = _g(manifest, "platform") or {}
        declared = list((mplat.get("postgres") or {}).get("extensions") or [])
        cplat = _g(catalog, "platform")
        cpg = (cplat or {}).get("postgres")
        self.schemas = (cpg or {}).get("schemas")
        ext_items = []
        to_create = []
        if self.is_pg:
            installed = {}
            for ext in (cpg or {}).get("extensions") or []:
                installed.setdefault(_g(ext, "name").lower(), ext)
            for i, ext in enumerate(declared):
                name = _g(ext, "name")
                schema = _g(ext, "schema")
                inst = installed.get(name.lower())
                if inst is None:
                    to_create.append(ext)
                    if schema is None:
                        sqls = dialect.create_extension(name, None)
                    elif self._schema_exists(schema):
                        sqls = dialect.create_extension(name, schema)
                    else:
                        sqls = list(dialect.create_schema(schema)) + \
                            list(dialect.create_extension(name, schema))
                    desc = "create extension " + name
                    if schema is not None:
                        desc += " in schema " + schema
                    if select is not None:
                        desc += (" (declared in dmt_project.yml, so created"
                                 " whatever --select selects)")
                    ext_items.append(self._pitem(
                        "create_extension", 0, (i,), sqls, "create_extension",
                        "additive", None, None, desc))
                elif schema is not None and \
                        _g(inst, "schema") != dialect.stored_name(schema):
                    self.warnings.append(
                        "extension %s is installed in schema %s, not %s; dmt "
                        "doesn't move it" % (name, _g(inst, "schema"), schema))
            if cplat is not None and "postgres" in cplat:
                self._resolve_opclasses(cpg.get("opclasses") or [], to_create)
        else:
            if declared:
                self.warnings.append(
                    "extensions in dmt_project.yml are used only on PostgreSQL")
            for node in self.nodes.values():
                if _g(node, "resource_type") != "entity":
                    continue
                for ix in _g(node, "indexes") or []:
                    if _g(ix, "postgres") is not None:
                        _set(ix, "postgres", None)
                        self.warnings.append(
                            "index %s of %s: its postgres options are not used "
                            "on %s" % (_g(ix, "name"), self.rk(node), self.dname))

        # ---- enforcement
        s = bool(strict or (_g(manifest, "defaults") or {}).get(
            "strict_constraints", False))
        self.modes = {}
        enforcement = {}
        errs = []
        key = getattr(dialect, "variant", None) or self.dname
        for uid, node in self.nodes.items():
            if _g(node, "resource_type") != "entity":
                continue
            r = dc.resolve_enforcement(node, self.cap, strict=s)
            m = dict(_g(r, "modes") or {})
            self.modes[uid] = m
            for e in _g(r, "errors") or []:
                errs.append("%s: %s" % (uid, e))
            phys = (_g(node, "physical") or {}).get(key, {})
            for e in dialect.validate_physical(phys):
                errs.append("%s: %s" % (uid, e))
            if select is None or uid in select:
                enforcement[uid] = m
        if errs:
            raise PlanError(errs)

        # ---- diff
        try:
            cs = self.de.diff(manifest, diff_catalog, dialect, self.modes,
                              previous=previous, repo_root=self.repo_root)
        except self.UO as e:
            raise PlanError([str(e)])
        dialect.bind(manifest)
        diff_warnings = list(_g(cs, "warnings") or [])
        diff_unmanaged = list(_g(cs, "unmanaged") or [])
        changes = []
        for i, c in enumerate(_g(cs, "changes") or []):
            changes.append({
                "kind": _g(c, "kind"), "unique_id": _g(c, "unique_id"),
                "relation_key": _g(c, "relation_key"),
                "classification": _g(c, "classification"),
                "column": _g(c, "column"), "constraint": _g(c, "constraint"),
                "constraint_kind": _g(c, "constraint_kind"),
                "detail": _g(c, "detail") or {},
                "message": _g(c, "message") or "", "idx": i})
        self.all_changes = changes
        if select is not None:
            had_drop = any(c["kind"] == "drop_table" for c in changes)
            changes = [c for c in changes if c["kind"] != "drop_table"
                       and c["unique_id"] in select]
            if had_drop:
                self.warnings.append(
                    "drop_table changes are skipped when selecting")

        defaults = _g(manifest, "defaults") or {}
        deferred = defaults.get("constraint_validation", "immediate") == "deferred"
        self.deferred = deferred and bool(_g(self.cap, "not_valid"))
        if deferred and not _g(self.cap, "not_valid"):
            self.warnings.append(
                "constraint_validation: deferred is not supported on %s; "
                "constraints are checked when they are added"
                % _g(self.cap, "dialect"))

        self.pos = {uid: i for i, uid in
                    enumerate(self.dg.deploy_order(manifest))}
        self.cyc = {_child_of(x) for x in self.dg.cyclic_foreign_keys(manifest)}

        self.add_index_keys = set()
        for c in changes:
            if c["kind"] == "add_index":
                self.add_index_keys.add(self._index_key(c, c["constraint"]))

        tables = {}
        for c in changes:
            tables.setdefault(c["unique_id"], []).append(c)
        created = [c["unique_id"] for c in changes if c["kind"] == "create_table"]
        items = list(ext_items)
        for uid, chs in tables.items():
            if chs[0]["kind"] == "drop_table":
                got = self._dropped(chs)
            elif uid in created:
                got = self._created(uid, chs)
            else:
                got = self._existing(uid, chs)
            for it in got:
                self.warnings.extend(it.get("warns", []))
            items.extend(got)

        schemas = set()
        for uid in created:
            n = self.nodes[uid]
            schemas.add((_g(n, "database"), _g(n, "schema")))
        for db, sch in sorted(schemas, key=lambda t: (t[0] or "", t[1] or "")):
            if self._schema_exists(sch):
                continue
            rk = "%s.%s" % (db, sch) if db else sch
            sqls = dialect.create_schema(sch, db) if db else \
                dialect.create_schema(sch)
            items.append(self._pitem("create_schema", 0, (db or "", sch), sqls,
                                     "create_schema", "additive", None, rk,
                                     "create schema " + rk))

        if self.errors:
            raise PlanError(self.errors)

        main = [it for it in items if it["phase"] != "validate"]
        val = [it for it in items if it["phase"] == "validate"]
        main.sort(key=lambda it: (_PHASE_POS[it["phase"]], it["sub"], it["key"]))
        first_add = {}
        for n, it in enumerate(main):
            if it["phase"] == "add_constraint":
                first_add.setdefault(it["unique_id"], n)
        val.sort(key=lambda it: (first_add.get(it["unique_id"], len(main)),
                                 it["vname"]))
        ordered = main + val

        for it in ordered:
            wc = it.get("warn_call")
            if wc is not None:
                msg = dialect.add_constraint_warning(*wc)
                if msg:
                    self.warnings.append(msg)

        steps = []
        for it in ordered:
            for sql in it["sqls"]:
                steps.append(PlanStep(
                    index=len(steps) + 1, phase=it["phase"], kind=it["kind"],
                    classification=it["classification"],
                    unique_id=it["unique_id"], relation_key=it["relation_key"],
                    sql=sql, description=it["description"],
                    reasons=[_reason(c) for c in it["reasons"]],
                    can_be_refused=it["can_be_refused"]))
        summary = {"additive": 0, "safe": 0, "destructive": 0}
        for g in group_steps(steps):
            summary[g.classification] += 1
        return Plan(
            metadata=mt.new_metadata(),
            project_name=_g(manifest, "project_name"),
            target_name=_g(manifest, "target_name"),
            adapter_type=_g(manifest, "adapter_type"),
            steps=steps, summary=summary,
            has_destructive=any(s.classification == "destructive" for s in steps),
            enforcement=enforcement,
            warnings=diff_warnings + self.warnings,
            unmanaged=sorted(diff_unmanaged + clashes))

    # ---- opclasses (R-PLAN-020)
    def _resolve_opclasses(self, ops, to_create):
        for node in self.nodes.values():
            if _g(node, "resource_type") != "entity":
                continue
            for ix in _g(node, "indexes") or []:
                pg = _g(ix, "postgres")
                if not pg or not pg.get("opclass"):
                    continue
                method = pg.get("method")
                pg["opclass"] = [self._opclass(n, method, _g(ix, "name"), ops,
                                               to_create)
                                 for n in pg["opclass"]]

    def _opclass(self, name, method, index, ops, to_create):
        if name is None or "." in name:
            return name
        found = [o for o in ops if _g(o, "name") == name
                 and _g(o, "method") == method]
        if any(_g(o, "is_visible") for o in found):
            return name
        if len(found) == 1:
            return "%s.%s" % (_g(found[0], "schema"), name)
        if found:
            raise PlanError([
                "operator class %s of index %s is in several schemas (%s); "
                "write the one you mean" % (name, index, ", ".join(
                    "%s.%s" % (_g(o, "schema"), name) for o in found))])
        if to_create:
            schemas = [_g(e, "schema") for e in to_create]
            if all(s is None for s in schemas):
                return name
            if len(set(schemas)) == 1:
                return "%s.%s" % (schemas[0], name)
            first = next(s for s in schemas if s is not None)
            raise PlanError([
                "operator class %s of index %s was not found, and the declared "
                "extensions go into different schemas, so dmt can't tell which "
                "one provides it; write the one you mean, such as %s.%s"
                % (name, index, first, name)])
        raise PlanError([
            "operator class %s for method %s of index %s was not found; declare "
            "the extension that provides it in dmt_project.yml, or write its "
            "schema-qualified name" % (name, method, index)])

    # ---- table categories
    def _dropped(self, chs):
        items = []
        for c in chs:
            cat = self.cat_nodes.get(c["unique_id"])
            try:
                got = self._cat_fk_drops(c, cat) if \
                    _g(self.cap, "drop_constraint") else []
                got.append(self._item(c, "drop", 2, (c["idx"],),
                                      self.d.drop_table(cat)))
                items.extend(got)
            except self.UO as e:
                self.errors.append("%s: %s" % (c["relation_key"], e))
        return items

    def _created(self, uid, chs):
        desired = self.nodes[uid]
        items = []
        try:
            for c in chs:
                if c["kind"] == "create_table":
                    if uid in self.cyc:
                        sqls = self.d.create_table(desired, self.modes[uid],
                                                   foreign_keys=False)
                    else:
                        sqls = self.d.create_table(desired, self.modes[uid])
                    items.append(self._item(c, "create_table", 0,
                                            (self._pos(uid),), sqls))
                    if uid in self.cyc:
                        items.extend(self._deferred_fks(uid, desired))
                else:
                    items.extend(self._render(c, desired, None, chs))
        except self.UO as e:
            self.errors.append("%s: %s" % (chs[0]["relation_key"], e))
            return []
        return items

    def _deferred_fks(self, uid, desired):
        items = []
        new = self.rk(desired)
        for j, fk in enumerate(_g(desired, "foreign_keys") or []):
            name = _g(fk, "name")
            mode = self.modes[uid].get(name)
            if mode not in ("native", "informational"):
                continue
            try:
                sqls = self.d.add_constraint(desired, "foreign_key", fk, mode)
            except self.UO:
                self.errors.append(
                    "%s: foreign key cycle cannot be declared on %s; set "
                    "enforcement: test" % (name, self.dname))
                continue
            items.append(self._pitem(
                "add_constraint", 3, (self._pos(uid), j), sqls, "add_constraint",
                "additive", uid, new, "add foreign_key %s on %s" % (name, new)))
        return items

    def _existing(self, uid, chs):
        desired = self.nodes[uid]
        cat = self._catalog_node(desired)
        items = []
        failed = None
        for c in chs:
            try:
                items.extend(self._render(c, desired, cat, chs))
            except self.UO:
                failed = c
                break
        if failed is not None:
            return self._planner_rebuild(uid, chs, failed, desired, cat)
        if _g(self.cap, "index_blocks_alter") and self._blocks(chs, desired) \
                and not any(c["kind"] == "rebuild_table" for c in chs):
            unm = [_g(e, "name") for e in (_g(cat, "meta") or {}).get(
                "unmodelled") or [] if _g(e, "kind") == "index"]
            if unm:
                self.errors.append(
                    "%s: %s can't change a table that has an index, and the "
                    "model can't hold %s; drop it by hand first"
                    % (chs[0]["relation_key"], self.dname, ", ".join(unm)))
            items = [it for it in items
                     if it["kind"] not in ("add_index", "drop_index")]
            first = chs[0]["idx"]
            old = self.rk(cat)
            new = self.rk(desired)
            for ix in _g(cat, "indexes") or []:
                name = _g(ix, "name")
                items.append(self._pitem(
                    "drop_constraint", 3, (first,),
                    self.d.drop_index(cat, name), "drop_index", "safe", uid,
                    old, "drop index %s on %s" % (name, old)))
            for ix in _g(desired, "indexes") or []:
                name = _g(ix, "name")
                items.append(self._pitem(
                    "index", 1, (first,), self.d.create_index(desired, ix),
                    "add_index", "safe", uid, new,
                    "create index %s on %s" % (name, new),
                    self._unique_refusable(ix, cat)))
        return items

    def _blocks(self, chs, desired):
        for c in chs:
            if c["kind"] in _BLOCKING:
                return True
            if c["kind"] == "add_column" and not _g(
                    _find(_g(desired, "columns"), c["column"]), "nullable", True):
                return True
        return False

    # ---- rendering one diff change
    def _index_key(self, c, name):
        node = self.nodes.get(c["unique_id"])
        return ((_g(node, "schema") or "").lower(), (name or "").lower())

    def _render(self, c, desired, cat, chs):
        k = c["kind"]
        d = c["detail"]
        i = c["idx"]
        uid = c["unique_id"]
        pos = self._pos(uid)
        D = self.d
        cols = _g(desired, "columns")
        if k == "rename_table":
            return [self._item(c, "rename", 0, (i,), D.rename_table(cat, d["to"]))]
        if k == "rename_column":
            return [self._item(c, "rename", 1, (i,),
                               D.rename_column(desired, d["from"], d["to"]))]
        if k == "add_column":
            return [self._item(c, "alter_column", 0, (pos, i),
                               D.add_column(desired, _find(cols, c["column"])))]
        if k == "alter_column_type":
            col = _find(cols, c["column"])
            sqls = D.alter_column_type(desired, col,
                                       old=self._old_col(c, col, cat))
            return [self._item(c, "alter_column", 0, (pos, i), sqls,
                               self._change_refusable(c, desired, cat))]
        if k == "alter_column_nullable":
            return [self._item(c, "alter_column", 0, (pos, i),
                               D.alter_column_nullable(desired,
                                                       _find(cols, c["column"])),
                               self._change_refusable(c, desired, cat))]
        if k == "alter_column_default":
            return [self._item(c, "alter_column", 0, (pos, i),
                               D.alter_column_default(desired,
                                                      _find(cols, c["column"])))]
        if k == "rebuild_table":
            return self._diff_rebuild(c, desired, cat, chs)
        if k == "add_constraint":
            return self._add_constraint(c, desired)
        if k == "validate_constraint":
            return [self._item(c, "validate", 0, (0,),
                               D.validate_constraint(desired, c["constraint_kind"],
                                                     d["name"]),
                               True, vname=d["name"])]
        if k == "drop_constraint":
            sub = 0 if c["constraint_kind"] == "foreign_key" else 1
            return [self._item(c, "drop_constraint", sub, (i,),
                               D.drop_constraint(cat, c["constraint_kind"],
                                                 d["name"]))]
        if k == "add_index":
            ix = _find(_g(desired, "indexes"), c["constraint"])
            return [self._item(c, "index", 0, (i,), D.create_index(desired, ix),
                               self._unique_refusable(ix, cat))]
        if k == "drop_index":
            if self._index_key(c, d["name"]) in self.add_index_keys:
                return [self._item(c, "drop_constraint", 2, (i,),
                                   D.drop_index(cat, d["name"]))]
            return [self._item(c, "drop", 0, (i,), D.drop_index(desired, d["name"]))]
        if k == "drop_column":
            return [self._item(c, "drop", 1, (i,),
                               D.drop_column(desired, c["column"]))]
        if k == "alter_table_comment":
            return [self._item(c, "metadata", 0, (i,), D.comment_table(desired))]
        if k == "alter_column_comment":
            return [self._item(c, "metadata", 0, (i,),
                               D.comment_column(desired, _find(cols, c["column"])))]
        g = self.mt.Grant(privilege=d["privilege"], to=[d["role"]])
        if k == "grant":
            return [self._item(c, "metadata", 1, (i,), D.grant(desired, g))]
        return [self._item(c, "metadata", 2, (i,), D.revoke(desired, g))]

    def _old_col(self, c, col, cat):
        name = _g(col, "name")
        rf = _g(col, "renamed_from")
        if rf and any(x["kind"] == "rename_column"
                      and x["unique_id"] == c["unique_id"]
                      and (x["detail"].get("to") or "").lower() == name.lower()
                      for x in self.all_changes):
            return _find(_g(cat, "columns"), rf)
        return _find(_g(cat, "columns"), name)

    def _constraint(self, node, kind, name):
        if kind == "primary_key":
            return _g(node, "primary_key")
        lists = {"unique": "unique_keys", "foreign_key": "foreign_keys",
                 "check": "checks"}
        found = _find(_g(node, lists[kind]), name)
        if found is None and kind == "check":
            found = _find(self.d.accepted_value_checks(node), name)
        return found

    def _add_constraint(self, c, desired):
        ck = c["constraint_kind"]
        name = c["constraint"]
        d = c["detail"]
        mode = d["mode"]
        k_obj = self._constraint(desired, ck, name)
        nv = self.deferred and ck in ("check", "foreign_key") and mode == "native"
        if nv:
            sqls = self.d.add_constraint(desired, ck, k_obj, mode, not_valid=True)
        else:
            sqls = self.d.add_constraint(desired, ck, k_obj, mode)
        sub = 0 if ck in ("primary_key", "unique") else 1 if ck == "check" else 2
        refusable = mode == "native" and not d.get("widens") and not nv
        out = [self._item(c, "add_constraint", sub, (c["idx"],), sqls, refusable,
                          warn_call=(desired, ck, k_obj, mode))]
        if nv:
            new = self.rk(desired)
            out.append(self._pitem(
                "validate", 0, (0,), self.d.validate_constraint(desired, ck, name),
                "validate_constraint", "safe", c["unique_id"], new,
                "validate %s %s on %s" % (ck, name, new), True, vname=name))
        return out

    def _cat_fk_drops(self, c, cat):
        old = self.rk(cat)
        items = []
        for fk in _g(cat, "foreign_keys") or []:
            name = _g(fk, "name")
            items.append(self._pitem(
                "drop_constraint", 0, (c["idx"],),
                self.d.drop_constraint(cat, "foreign_key", name),
                "drop_constraint", "safe", c["unique_id"], old,
                "drop foreign_key %s on %s" % (name, old)))
        return items

    def _diff_rebuild(self, c, desired, cat, chs):
        items = self._cat_fk_drops(c, cat) if \
            _g(self.cap, "drop_constraint") else []
        old = cat
        ren = next((x for x in chs if x["kind"] == "rename_table"), None)
        if ren is not None:
            old = copy.copy(cat)
            _set(old, "name", ren["detail"]["to"])
        sqls = self.d.rebuild_table(old, desired, self.modes[c["unique_id"]])
        lost = self._losses(cat, desired)
        warns = [self._loss_warning(self.rk(desired), lost)] if lost else []
        items.append(self._item(c, "rebuild", 0, (self._pos(c["unique_id"]),
                                                  c["idx"]),
                                sqls, True, warns=warns))
        return items

    def _planner_rebuild(self, uid, chs, failed, desired, cat):
        rk = chs[0]["relation_key"]
        reason = "%s not supported on %s" % (failed["kind"], self.dname)
        if failed["kind"] == "drop_constraint" and \
                failed["constraint_kind"] == "foreign_key":
            fks = [self._fk_text(x, desired, cat) for x in chs
                   if x["kind"] == "drop_constraint"
                   and x["constraint_kind"] == "foreign_key"]
            reason = ("%s can't drop the foreign key %s, so the table is "
                      "recreated without it and every row is copied"
                      % (self.dname, ", ".join(fks)))
        message = "rebuild %s: %s (%s)" % (
            rk, reason, "; ".join(x["message"] for x in chs))
        try:
            items = self._cat_fk_drops(chs[0], cat) if \
                _g(self.cap, "drop_constraint") else []
            sqls = self.d.rebuild_table(cat, desired, self.modes[uid])
        except self.UO as e:
            self.errors.append("%s: cannot rebuild on %s: %s" % (rk, self.dname, e))
            return []
        lost = self._losses(cat, desired)
        safe = not lost and self._rebuild_safe(chs, desired)
        refusable = not safe and any(
            x["kind"] == "rebuild_table" or self._change_refusable(x, desired, cat)
            for x in chs)
        warns = ["rebuilding %s: %s" % (rk, reason)]
        if lost:
            warns.append(self._loss_warning(rk, lost))
        items.append({
            "phase": "rebuild", "sub": 0, "key": (self._pos(uid), chs[0]["idx"]),
            "kind": "rebuild_table",
            "classification": "safe" if safe else "destructive",
            "unique_id": uid, "relation_key": rk, "description": message,
            "reasons": list(chs), "sqls": list(sqls),
            "can_be_refused": refusable, "warns": warns})
        return items

    def _fk_text(self, x, desired, cat):
        name = x["detail"]["name"]
        cfk = _find(_g(cat, "foreign_keys"), name)
        cols = list(_g(cfk, "columns") or [])
        ref_rk = self.rk(self.catalog_all[_g(cfk, "ref_unique_id")])
        shown = name
        low = [c.lower() for c in cols]
        for dfk in _g(desired, "foreign_keys") or []:
            dref = self.nodes.get(_g(dfk, "ref_unique_id"))
            if [c.lower() for c in _g(dfk, "columns") or []] == low and \
                    dref is not None and self.rk(dref).lower() == ref_rk.lower():
                shown = _g(dfk, "name")
                break
        return "%s (%s) to %s" % (shown, ", ".join(cols), ref_rk)

    # ---- classification helpers
    def _unique_refusable(self, ix, cat):
        if not _g(ix, "unique"):
            return False
        cols = frozenset(c.lower() for c in _g(ix, "columns") or [])
        return not any(
            _g(ci, "unique") and
            frozenset(c.lower() for c in _g(ci, "columns") or []) == cols
            for ci in _g(cat, "indexes") or [])

    def _change_refusable(self, x, desired, cat):
        k = x["kind"]
        d = x["detail"]
        if k == "add_constraint":
            return d.get("mode") == "native" and not d.get("widens")
        if k == "alter_column_nullable":
            return d.get("nullable") is False
        if k == "alter_column_type":
            return d.get("change") != "widening"
        if k == "add_index":
            return self._unique_refusable(
                _find(_g(desired, "indexes"), x["constraint"]), cat)
        return False

    def _rebuild_safe(self, chs, desired):
        cols = _g(desired, "columns")
        widens = {x["detail"].get("widens") for x in chs
                  if x["kind"] == "add_constraint" and x["detail"].get("widens")}

        def ident(x):
            return x["kind"] == "add_column" and \
                bool(_g(_find(cols, x["column"]), "identity"))

        trigger = any(
            (x["kind"] == "add_constraint" and x["detail"].get("widens"))
            or ident(x)
            or (x["kind"] == "drop_constraint"
                and x["constraint_kind"] == "foreign_key")
            for x in chs)

        def allowed(x):
            k = x["kind"]
            d = x["detail"]
            if k == "add_constraint":
                return bool(d.get("widens"))
            if k == "drop_constraint":
                return d.get("name") in widens or \
                    x["constraint_kind"] == "foreign_key"
            if k == "add_column":
                return not d.get("requires_empty_table") or ident(x)
            return k in ("alter_table_comment", "alter_column_comment")

        return trigger and all(allowed(x) for x in chs)

    def _losses(self, cat, desired):
        items = []
        lists = {"column": "columns", "unique": "unique_keys",
                 "foreign_key": "foreign_keys", "check": "checks",
                 "index": "indexes"}
        for e in (_g(cat, "meta") or {}).get("unmodelled") or []:
            kind = _g(e, "kind")
            name = _g(e, "name")
            if kind == "table":
                continue
            if kind in lists and _find(_g(desired, lists[kind]), name) is not None:
                continue
            if kind == "primary_key" and _g(desired, "primary_key") is not None:
                continue
            if kind == "default":
                if _g(_find(_g(desired, "columns"), name), "default") is not None:
                    continue
                items.append("the default of %s" % name)
            else:
                items.append("the %s %s" % (kind.replace("_", " "), name))
        for col in _g(cat, "columns") or []:
            et = (_g(col, "meta") or {}).get("enum_type")
            if et and _find(_g(desired, "columns"), _g(col, "name")) is not None:
                items.append("the enum type %s of %s" % (et, _g(col, "name")))
        return items

    def _loss_warning(self, rk, lost):
        return "rebuilding %s loses %s, which the model can't hold" % (
            rk, ", ".join(lost))


# --------------------------------------------------------------- library

def plan(manifest, catalog, dialect, *, previous=None, select=None,
         strict=False, repo_root=None):
    return _Planner(repo_root).run(manifest, catalog, dialect, previous,
                                   select, strict)


def group_steps(steps):
    groups = []
    for s in steps:
        key = (_g(s, "description"), _g(s, "kind"), _g(s, "classification"),
               _g(s, "unique_id"))
        idx = _g(s, "index")
        if groups:
            g = groups[-1]
            if (g.description, g.kind, g.classification, g.unique_id) == key:
                g.last = idx
                g.label = "[%s-%s]" % (g.first, g.last)
                g.steps.append(s)
                continue
        groups.append(StepGroup(
            first=idx, last=idx, label="[%s]" % idx, kind=key[1],
            classification=key[2], unique_id=key[3], description=key[0],
            steps=[s]))
    return groups


def _step_dict(s):
    return {
        "index": s.index, "phase": s.phase, "kind": s.kind,
        "classification": s.classification, "unique_id": s.unique_id,
        "relation_key": s.relation_key, "sql": s.sql,
        "description": s.description, "reasons": copy.deepcopy(s.reasons),
        "can_be_refused": s.can_be_refused,
    }


def plan_to_dict(p):
    return {
        "metadata": copy.deepcopy(p.metadata),
        "project_name": p.project_name,
        "target_name": p.target_name,
        "adapter_type": p.adapter_type,
        "steps": [_step_dict(s) for s in p.steps],
        "summary": dict(p.summary),
        "has_destructive": p.has_destructive,
        "enforcement": copy.deepcopy(p.enforcement),
        "warnings": list(p.warnings),
        "unmanaged": list(p.unmanaged),
    }


def render_sql(p):
    s = p.summary
    head = [
        "-- dmt plan for %s on %s (%s)" % (p.project_name, p.target_name,
                                         p.adapter_type),
        "-- %s additive, %s safe, %s destructive" % (
            s.get("additive", 0), s.get("safe", 0), s.get("destructive", 0)),
    ]
    groups = group_steps(p.steps)
    if not groups:
        return "\n".join(head + ["-- no changes"]) + "\n"
    blocks = ["\n".join(head)]
    for g in groups:
        lines = ["-- %s %s: %s" % (g.label, g.classification, g.description)]
        for st in g.steps:
            lines.append("%s;" % _g(st, "sql"))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def write_plan(p, target_dir):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(plan_to_dict(p), indent=2) + "\n")
    with open(os.path.join(target_dir, "plan.sql"), "w", encoding="utf-8") as f:
        f.write(render_sql(p))


def read_plan(path):
    if not os.path.isfile(path):
        raise PlanError(["%s: plan file not found" % path])
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    version = (d.get("metadata") or {}).get("dmt_schema_version")
    if version != 1:
        raise PlanError(["%s: unsupported dmt_schema_version %r" % (path, version)])
    steps = [PlanStep(
        index=s["index"], phase=s["phase"], kind=s["kind"],
        classification=s["classification"], unique_id=s["unique_id"],
        relation_key=s["relation_key"], sql=s["sql"],
        description=s["description"], reasons=s.get("reasons", []),
        can_be_refused=s.get("can_be_refused", False))
        for s in d.get("steps") or []]
    return Plan(
        metadata=d.get("metadata"), project_name=d.get("project_name"),
        target_name=d.get("target_name"), adapter_type=d.get("adapter_type"),
        steps=steps, summary=d.get("summary") or {},
        has_destructive=d.get("has_destructive", False),
        enforcement=d.get("enforcement") or {},
        warnings=d.get("warnings") or [], unmanaged=d.get("unmanaged") or [])
