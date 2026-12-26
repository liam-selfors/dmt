"""Migration planner: turns the differences between a manifest and a target's
catalog into an ordered, dialect-rendered deployment plan."""

import copy
import dataclasses
import importlib.util
import json
import os
import sys
import types
from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

_DEPS = {
    "dialect_core": "dialect-core",
    "diff_engine": "diff-engine",
    "dependency_graph": "dependency-graph",
    "manifest_types": "manifest-types",
}


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(name, repo_root):
    slug = _DEPS[name]
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class PlanError(Exception):
    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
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
    sql: str = ""
    description: str = ""
    reasons: list = field(default_factory=list)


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


@dataclass
class StepGroup:
    first: int = 0
    last: int = 0
    label: str = ""
    kind: str = None
    classification: str = None
    unique_id: str = None
    description: str = ""
    steps: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Phases (buckets in execution order)
# ---------------------------------------------------------------------------

(B_EXT, B_SCHEMA, B_DROP_FK, B_DROP_OTHER, B_DROP_REPLACED_IX,
 B_DROP_BLOCKING_IX, B_REN_TABLE, B_REN_COL, B_CREATE, B_ALTER, B_REBUILD,
 B_ADD_KEY, B_ADD_CHECK, B_ADD_FK, B_ADD_DEFERRED, B_INDEX, B_META,
 B_DROP_IX, B_DROP_COL, B_DROP_TABLE, B_VALIDATE) = range(21)

_PHASES = {
    B_EXT: "create_extension",
    B_SCHEMA: "create_schema",
    B_DROP_FK: "drop_constraint",
    B_DROP_OTHER: "drop_constraint",
    B_DROP_REPLACED_IX: "drop_constraint",
    B_DROP_BLOCKING_IX: "drop_constraint",
    B_REN_TABLE: "rename",
    B_REN_COL: "rename",
    B_CREATE: "create_table",
    B_ALTER: "alter_column",
    B_REBUILD: "rebuild",
    B_ADD_KEY: "add_constraint",
    B_ADD_CHECK: "add_constraint",
    B_ADD_FK: "add_constraint",
    B_ADD_DEFERRED: "add_constraint",
    B_INDEX: "index",
    B_META: "metadata",
    B_DROP_IX: "drop",
    B_DROP_COL: "drop",
    B_DROP_TABLE: "drop",
    B_VALIDATE: "validate",
}

_ADD_BUCKETS = (B_ADD_KEY, B_ADD_CHECK, B_ADD_FK, B_ADD_DEFERRED)

_BLOCKING_KINDS = ("rename_table", "rename_column", "drop_column",
                   "alter_column_type", "alter_column_nullable")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _find(items, name):
    items = list(items or [])
    for item in items:
        if _g(item, "name") == name:
            return item
    low = str(name).lower()
    for item in items:
        if str(_g(item, "name")).lower() == low:
            return item
    return None


def _spell(node, name=None):
    parts = [_g(node, "database"), _g(node, "schema"),
             name if name is not None else _g(node, "name")]
    if not parts[0]:
        parts = parts[1:]
    return ".".join(str(p) for p in parts)


def _reason(change):
    return {
        "kind": _g(change, "kind"),
        "column": _g(change, "column"),
        "constraint": _g(change, "constraint"),
        "constraint_kind": _g(change, "constraint_kind"),
        "detail": dict(_g(change, "detail") or {}),
        "message": _g(change, "message"),
    }


def _ext(ext):
    if isinstance(ext, str):
        return ext, None
    return _g(ext, "name"), _g(ext, "schema")


def _cyclic_children(manifest, items):
    out = set()
    for item in items:
        if isinstance(item, (tuple, list)):
            out.add(item[0])
            continue
        uid = _g(item, "unique_id") or _g(item, "child") or _g(item, "child_unique_id")
        if uid is None:
            uid = next((u for u, n in manifest.nodes.items()
                        if item in (_g(n, "foreign_keys") or [])), None)
        out.add(uid)
    return out


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------

class _Planner:
    def __init__(self, deps, manifest, catalog, dialect, select):
        self.dc, self.de, self.dg, self.mt = deps
        self.U = self.dc.UnsupportedOperation
        self.m = manifest
        self.cat = catalog
        self.dl = dialect
        self.caps = _g(dialect, "capabilities")
        self.dname = _g(self.caps, "dialect")
        self.select = select
        self.warnings = []
        self.errors = []
        self.entries = []
        self.seq = 0
        self.destructive = False
        self.not_valid = False
        self.modes = {}
        self.rank = {}
        self.cyclic = set()
        self.added_ix = set()

    # -- building blocks ---------------------------------------------------

    def _rk(self, node):
        return self.mt.relation_key(node)

    def _entry(self, bucket, steps, uid, name=None, warn=None):
        self.seq += 1
        return {"bucket": bucket, "steps": steps, "uid": uid, "name": name,
                "warn": warn, "seq": self.seq}

    def _steps(self, sqls, kind, classification, uid, rk, description, reasons):
        return [PlanStep(kind=kind, classification=classification, unique_id=uid,
                         relation_key=rk, sql=sql, description=description,
                         reasons=list(reasons))
                for sql in sqls]

    def _change_steps(self, change, sqls):
        return self._steps(sqls, _g(change, "kind"), _g(change, "classification"),
                           _g(change, "unique_id"), _g(change, "relation_key"),
                           _g(change, "message"), [_reason(change)])

    def _mark(self, changes):
        if any(_g(c, "classification") == "destructive" for c in changes):
            self.destructive = True

    def _catalog_for(self, node, rename_from):
        key = _spell(node, rename_from)
        nodes = list((_g(self.cat, "nodes") or {}).values())
        for c in nodes:
            if _spell(c) == key:
                return c
        for c in nodes:
            if _spell(c).lower() == key.lower():
                return c
        return None

    def _constraint(self, node, kind, name):
        if kind == "primary_key":
            return _g(node, "primary_key")
        if kind == "unique":
            items = _g(node, "unique_keys") or []
        elif kind == "foreign_key":
            items = _g(node, "foreign_keys") or []
        else:
            items = list(_g(node, "checks") or []) + list(
                self.dl.accepted_value_checks(node) or [])
        return _find(items, name)

    def _ix_name(self, change):
        return _g(change, "constraint") or (_g(change, "detail") or {}).get("name")

    def _old_column(self, column, x):
        cname = _g(column, "name")
        renamed = any(
            _g(c, "kind") == "rename_column"
            and str((_g(c, "detail") or {}).get("to")).lower() == str(cname).lower()
            for c in x.changes)
        target = _g(column, "renamed_from") if renamed else cname
        return _find(_g(x.cat, "columns") or [], target)

    def _blocks(self, node, change):
        kind = _g(change, "kind")
        if kind == "add_column":
            col = _find(_g(node, "columns") or [], _g(change, "column"))
            return not _g(col, "nullable", True)
        return kind in _BLOCKING_KINDS

    def _fk_drops(self, cat, uid):
        if not _g(self.caps, "drop_constraint"):
            return []
        old = self._rk(cat)
        out = []
        for fk in _g(cat, "foreign_keys") or []:
            name = _g(fk, "name")
            sqls = self.dl.drop_constraint(cat, "foreign_key", name)
            out.append(self._entry(B_DROP_FK, self._steps(
                sqls, "drop_constraint", "safe", uid, old,
                f"drop foreign_key {name} on {old}", []), uid))
        return out

    # -- rendering one diff change ----------------------------------------

    def _render(self, c, x):
        dl = self.dl
        kind = _g(c, "kind")
        d = _g(c, "detail") or {}
        n = x.node
        cat = x.cat
        uid = x.uid
        ck = _g(c, "constraint_kind")
        col = _g(c, "column")
        extra = []
        name = None
        warn = None
        if kind == "create_table":
            bucket, sqls = B_CREATE, dl.create_table(n, x.modes, foreign_keys=not x.cyclic)
        elif kind == "drop_table":
            bucket, sqls = B_DROP_TABLE, dl.drop_table(cat)
        elif kind == "rename_table":
            bucket, sqls = B_REN_TABLE, dl.rename_table(cat, d.get("to"))
        elif kind == "rename_column":
            bucket, sqls = B_REN_COL, dl.rename_column(n, d.get("from"), d.get("to"))
        elif kind == "rebuild_table":
            old = cat
            if x.rename_to is not None:
                old = copy.copy(cat)
                old.name = x.rename_to
            bucket, sqls = B_REBUILD, dl.rebuild_table(old, n, x.modes)
        elif kind == "add_column":
            bucket, sqls = B_ALTER, dl.add_column(n, _find(n.columns, col))
        elif kind == "drop_column":
            bucket, sqls = B_DROP_COL, dl.drop_column(n, col)
        elif kind == "alter_column_type":
            column = _find(n.columns, col)
            bucket, sqls = B_ALTER, dl.alter_column_type(
                n, column, old=self._old_column(column, x))
        elif kind == "alter_column_nullable":
            bucket, sqls = B_ALTER, dl.alter_column_nullable(n, _find(n.columns, col))
        elif kind == "alter_column_default":
            bucket, sqls = B_ALTER, dl.alter_column_default(n, _find(n.columns, col))
        elif kind == "alter_table_comment":
            bucket, sqls = B_META, dl.comment_table(n)
        elif kind == "alter_column_comment":
            bucket, sqls = B_META, dl.comment_column(n, _find(n.columns, col))
        elif kind in ("grant", "revoke"):
            grant = self.mt.Grant(privilege=d.get("privilege"), to=[d.get("role")])
            bucket, sqls = B_META, getattr(dl, kind)(n, grant)
        elif kind == "add_constraint":
            name = _g(c, "constraint")
            k = self._constraint(n, ck, name)
            mode = x.modes.get(name, d.get("mode"))
            bucket = {"primary_key": B_ADD_KEY, "unique": B_ADD_KEY,
                      "check": B_ADD_CHECK}.get(ck, B_ADD_FK)
            if (x.existing and self.not_valid and ck in ("check", "foreign_key")
                    and mode == "native"):
                sqls = dl.add_constraint(n, ck, k, mode, not_valid=True)
                new = self._rk(n)
                extra.append(self._entry(B_VALIDATE, self._steps(
                    dl.validate_constraint(n, ck, name), "validate_constraint",
                    "safe", uid, new, f"validate {ck} {name} on {new}", []),
                    uid, name=name))
            else:
                sqls = dl.add_constraint(n, ck, k, mode)
            if x.existing:
                warn = (n, ck, k, mode)
        elif kind == "drop_constraint":
            bucket = B_DROP_FK if ck == "foreign_key" else B_DROP_OTHER
            sqls = dl.drop_constraint(cat, ck, d.get("name"))
        elif kind == "validate_constraint":
            name = d.get("name")
            bucket, sqls = B_VALIDATE, dl.validate_constraint(n, ck, name)
        elif kind == "add_index":
            bucket, sqls = B_INDEX, dl.create_index(n, _find(n.indexes, self._ix_name(c)))
        else:  # drop_index
            key = (str(_g(n, "schema")).lower(), str(d.get("name")).lower())
            if key in self.added_ix:
                bucket, sqls = B_DROP_REPLACED_IX, dl.drop_index(cat, d.get("name"))
            else:
                bucket, sqls = B_DROP_IX, dl.drop_index(n, d.get("name"))
        main = self._entry(bucket, self._change_steps(c, sqls), uid, name=name, warn=warn)
        return [main] + extra

    # -- tables ------------------------------------------------------------

    def _created(self, uid, chs):
        n = self.m.nodes[uid]
        rk = self._rk(n)
        modes = self.modes.get(uid, {})
        cyclic = uid in self.cyclic
        x = types.SimpleNamespace(uid=uid, node=n, cat=None, modes=modes, changes=chs,
                                  existing=False, cyclic=cyclic, rename_to=None)
        entries = []
        try:
            for c in chs:
                entries += self._render(c, x)
        except self.U as e:
            self.errors.append(f"{rk}: {e}")
            return
        if cyclic:
            for fk in _g(n, "foreign_keys") or []:
                fname = _g(fk, "name")
                mode = modes.get(fname)
                if mode not in ("native", "informational"):
                    continue
                try:
                    sqls = self.dl.add_constraint(n, "foreign_key", fk, mode)
                except self.U:
                    self.errors.append(
                        f"{fname}: foreign key cycle cannot be declared on "
                        f"{self.dname}; set enforcement: test")
                    continue
                entries.append(self._entry(B_ADD_DEFERRED, self._steps(
                    sqls, "add_constraint", "additive", uid, rk,
                    f"add foreign_key {fname} on {rk}", []), uid))
        self.entries += entries
        self._mark(chs)

    def _dropped(self, uid, chs):
        cat = (_g(self.cat, "nodes") or {}).get(uid)
        rk = self._rk(cat)
        x = types.SimpleNamespace(uid=uid, node=None, cat=cat, modes={}, changes=chs,
                                  existing=False, cyclic=False, rename_to=None)
        try:
            entries = self._fk_drops(cat, uid)
            for c in chs:
                entries += self._render(c, x)
        except self.U as e:
            self.errors.append(f"{rk}: {e}")
            return
        self.entries += entries
        self._mark(chs)

    def _existing(self, uid, chs):
        n = self.m.nodes[uid]
        rename = next((c for c in chs if _g(c, "kind") == "rename_table"), None)
        rdetail = (_g(rename, "detail") or {}) if rename is not None else {}
        cat = self._catalog_for(n, rdetail.get("from") if rename is not None else None)
        modes = self.modes.get(uid, {})
        rebuild = next((c for c in chs if _g(c, "kind") == "rebuild_table"), None)
        blocking = (bool(_g(self.caps, "index_blocks_alter")) and rebuild is None
                    and any(self._blocks(n, c) for c in chs))
        planned = [c for c in chs
                   if not (blocking and _g(c, "kind") in ("add_index", "drop_index"))]
        x = types.SimpleNamespace(
            uid=uid, node=n, cat=cat, modes=modes, changes=chs,
            existing=rebuild is None, cyclic=False,
            rename_to=rdetail.get("to") if rename is not None else None)
        entries = []
        failed = None
        failed_kind = None
        try:
            for c in planned:
                failed, failed_kind = c, _g(c, "kind")
                entries += self._render(c, x)
            if rebuild is not None:
                failed, failed_kind = rebuild, "rebuild_table"
                entries += self._fk_drops(cat, uid)
            if blocking:
                old = self._rk(cat)
                new = self._rk(n)
                failed, failed_kind = None, "drop_index"
                for ix in _g(cat, "indexes") or []:
                    iname = _g(ix, "name")
                    entries.append(self._entry(B_DROP_BLOCKING_IX, self._steps(
                        self.dl.drop_index(cat, iname), "drop_index", "safe", uid, old,
                        f"drop index {iname} on {old}", []), uid))
                failed_kind = "add_index"
                for ix in _g(n, "indexes") or []:
                    iname = _g(ix, "name")
                    entries.append(self._entry(B_INDEX, self._steps(
                        self.dl.create_index(n, ix), "add_index", "safe", uid, new,
                        f"create index {iname} on {new}", []), uid))
        except self.U:
            self._rebuild(uid, n, cat, chs, failed, failed_kind, modes)
            return
        self.entries += entries
        self._mark(planned)

    def _fk_text(self, n, cat, change):
        cname = (_g(change, "detail") or {}).get("name")
        cfk = _find(_g(cat, "foreign_keys") or [], cname)
        cols = list(_g(cfk, "columns") or [])
        ref = (_g(self.cat, "nodes") or {}).get(_g(cfk, "ref_unique_id"))
        refkey = self._rk(ref)
        name = cname
        for dfk in _g(n, "foreign_keys") or []:
            dref = self.m.nodes.get(_g(dfk, "ref_unique_id"))
            same_cols = [str(s).lower() for s in _g(dfk, "columns") or []] == \
                [str(s).lower() for s in cols]
            if same_cols and dref is not None and self._rk(dref).lower() == refkey.lower():
                name = _g(dfk, "name")
                break
        return f"{name} ({', '.join(cols)}) to {refkey}"

    def _rebuild_safe(self, n, chs):
        def kind(c):
            return _g(c, "kind")

        def det(c):
            return _g(c, "detail") or {}

        def ident(c):
            return kind(c) == "add_column" and bool(
                _g(_find(_g(n, "columns") or [], _g(c, "column")), "identity", False))

        def fkdrop(c):
            return kind(c) == "drop_constraint" and _g(c, "constraint_kind") == "foreign_key"

        widening = [c for c in chs if kind(c) == "add_constraint" and "widens" in det(c)]
        widened = {det(c)["widens"] for c in widening}
        if not (widening or any(ident(c) or fkdrop(c) for c in chs)):
            return False

        def allowed(c):
            if kind(c) == "add_constraint":
                return "widens" in det(c)
            if kind(c) == "drop_constraint":
                return det(c).get("name") in widened or fkdrop(c)
            if kind(c) == "add_column":
                return not det(c).get("requires_empty_table") or ident(c)
            return kind(c) in ("alter_table_comment", "alter_column_comment")

        return all(allowed(c) for c in chs)

    def _rebuild(self, uid, n, cat, chs, failed, failed_kind, modes):
        rk = self._rk(n)
        if failed_kind == "drop_constraint" and _g(failed, "constraint_kind") == "foreign_key":
            fks = [self._fk_text(n, cat, c) for c in chs
                   if _g(c, "kind") == "drop_constraint"
                   and _g(c, "constraint_kind") == "foreign_key"]
            reason = (f"{self.dname} can't drop the foreign key {', '.join(fks)}, "
                      f"so the table is recreated without it and every row is copied")
        else:
            reason = f"{failed_kind} not supported on {self.dname}"
        message = f"rebuild {rk}: {reason} ({'; '.join(str(_g(c, 'message')) for c in chs)})"
        classification = "safe" if self._rebuild_safe(n, chs) else "destructive"
        try:
            entries = self._fk_drops(cat, uid)
            sqls = self.dl.rebuild_table(cat, n, modes)
        except self.U as e:
            self.errors.append(f"{rk}: cannot rebuild on {self.dname}: {e}")
            return
        steps = self._steps(sqls, "rebuild_table", classification, uid, rk, message,
                            [_reason(c) for c in chs])
        self.entries += entries + [self._entry(B_REBUILD, steps, uid)]
        self.warnings.append(f"rebuilding {rk}: {reason}")
        if classification == "destructive":
            self.destructive = True

    # -- platform (D18) ----------------------------------------------------

    def _opclass(self, op, method, index, opclasses, to_create):
        if op is None or "." in op:
            return op
        found = [o for o in opclasses
                 if _g(o, "name") == op and _g(o, "method") == method]
        if any(_g(o, "is_visible") for o in found):
            return op
        schemas = sorted({str(_g(o, "schema")) for o in found})
        if len(schemas) == 1:
            return f"{schemas[0]}.{op}"
        if schemas:
            listed = ", ".join(f"{s}.{op}" for s in schemas)
            raise PlanError([f"operator class {op} of index {index} is in several "
                             f"schemas ({listed}); write the one you mean"])
        if to_create:
            declared = {schema for _, schema in to_create}
            if len(declared) == 1 and None not in declared:
                return f"{next(iter(declared))}.{op}"
            if declared == {None}:
                return op
        raise PlanError([f"operator class {op} for method {method} of index {index} "
                         f"was not found; declare the extension that provides it in "
                         f"dmt_project.yml, or write its schema-qualified name"])

    def _platform(self, entities):
        declared = ((_g(self.m, "platform") or {}).get("postgres") or {}).get("extensions") or []
        cat_platform = _g(self.cat, "platform")
        dialect_name = _g(self.dl, "name")
        if dialect_name != "postgres":
            if declared:
                self.warnings.append("extensions in dmt_project.yml are used only on PostgreSQL")
            for _, n in entities:
                for ix in _g(n, "indexes") or []:
                    if _g(ix, "postgres") is not None:
                        ix.postgres = None
                        self.warnings.append(
                            f"index {_g(ix, 'name')} of {self._rk(n)}: its postgres "
                            f"options are not used on {dialect_name}")
            return
        installed = ((cat_platform or {}).get("postgres") or {}).get("extensions") or []
        to_create = []
        for ext in declared:
            name, schema = _ext(ext)
            found = next((i for i in installed
                          if str(_g(i, "name")).lower() == str(name).lower()), None)
            if found is None:
                to_create.append((name, schema))
            elif schema is not None and _g(found, "schema") != schema:
                self.warnings.append(
                    f"extension {name} is installed in schema {_g(found, 'schema')}, "
                    f"not {schema}; dmt doesn't move it")
        suffix = (" (declared in dmt_project.yml, so created whatever --select selects)"
                  if self.select is not None else "")
        for name, schema in to_create:
            description = (f"create extension {name}"
                           + (f" in schema {schema}" if schema else "") + suffix)
            self.entries.append(self._entry(B_EXT, self._steps(
                self.dl.create_extension(name, schema), "create_extension", "additive",
                None, None, description, []), None))
        if cat_platform is None:
            return
        opclasses = (cat_platform.get("postgres") or {}).get("opclasses") or []
        for _, n in entities:
            for ix in _g(n, "indexes") or []:
                pg = _g(ix, "postgres")
                if pg and pg.get("opclass"):
                    pg["opclass"] = [
                        self._opclass(op, pg.get("method"), _g(ix, "name"), opclasses, to_create)
                        for op in pg["opclass"]]

    # -- ordering ----------------------------------------------------------

    def _ordered(self):
        big = len(self.rank)

        def rank(uid):
            return self.rank.get(uid, big)

        buckets = {}
        for e in self.entries:
            buckets.setdefault(e["bucket"], []).append(e)
        out = []
        pos = {}
        for b in range(len(_PHASES)):
            items = buckets.get(b, [])
            if b == B_VALIDATE:
                items = sorted(items, key=lambda e: (
                    e["uid"] not in pos, pos.get(e["uid"], rank(e["uid"])),
                    str(e["name"]), e["seq"]))
            else:
                items = sorted(items, key=lambda e: (rank(e["uid"]), e["seq"]))
            if b in _ADD_BUCKETS:
                for e in items:
                    pos.setdefault(e["uid"], len(pos))
            out += items
        return out

    # -- main --------------------------------------------------------------

    def run(self, previous, strict, repo_root):
        dc, de, dg, mt = self.dc, self.de, self.dg, self.mt

        # R-PLAN-018: catalog nodes whose names clash by case
        cat_nodes = dict(_g(self.cat, "nodes") or {})
        clash = [_spell(c) for c in cat_nodes.values()
                 if (_g(c, "meta") or {}).get("case_clash")]
        if clash:
            cat = copy.copy(self.cat)
            cat.nodes = {u: c for u, c in cat_nodes.items()
                         if not (_g(c, "meta") or {}).get("case_clash")}
            self.cat = cat

        m = self.m = copy.deepcopy(self.m)
        entities = [(u, n) for u, n in m.nodes.items() if _g(n, "resource_type") == "entity"]

        # R-PLAN-001
        defaults = _g(m, "defaults") or {}
        strict_flag = bool(strict or defaults.get("strict_constraints"))
        physical_key = _g(self.dl, "variant") or _g(self.dl, "name")
        messages = []
        for uid, n in entities:
            resolved = dc.resolve_enforcement(n, self.caps, strict=strict_flag)
            messages += [f"{uid}: {e}" for e in (_g(resolved, "errors") or [])]
            options = (_g(n, "physical") or {}).get(physical_key, {})
            messages += [f"{uid}: {e}" for e in (self.dl.validate_physical(options) or [])]
            self.modes[uid] = dict(_g(resolved, "modes") or {})
        if messages:
            raise PlanError(messages)

        # R-PLAN-013
        deferred = defaults.get("constraint_validation", "immediate") == "deferred"
        self.not_valid = deferred and bool(_g(self.caps, "not_valid"))
        if deferred and not self.not_valid:
            self.warnings.append(
                f"constraint_validation: deferred is not supported on {self.dname}; "
                f"constraints are checked when they are added")

        # R-PLAN-019 / R-PLAN-020
        self._platform(entities)

        # R-PLAN-002
        try:
            cs = de.diff(m, self.cat, self.dl, self.modes, previous=previous,
                         repo_root=repo_root)
        except self.U as e:
            raise PlanError([str(e)]) from None
        self.dl.bind(m)
        changes = list(_g(cs, "changes") or [])

        # R-PLAN-006
        if self.select is not None:
            selected = set(self.select)
            if any(_g(c, "kind") == "drop_table" for c in changes):
                self.warnings.append("drop_table changes are skipped when selecting")
            changes = [c for c in changes
                       if _g(c, "unique_id") in selected and _g(c, "kind") != "drop_table"]

        order = list(dg.deploy_order(m) or [])
        self.rank = {u: i for i, u in enumerate(order)}
        self.cyclic = _cyclic_children(m, dg.cyclic_foreign_keys(m) or [])
        for c in changes:
            if _g(c, "kind") == "add_index":
                node = m.nodes.get(_g(c, "unique_id"))
                self.added_ix.add((str(_g(node, "schema")).lower(),
                                   str(self._ix_name(c)).lower()))

        by_uid = {}
        for c in changes:
            by_uid.setdefault(_g(c, "unique_id"), []).append(c)
        created = []
        for uid, chs in by_uid.items():
            kinds = {_g(c, "kind") for c in chs}
            if "create_table" in kinds:
                created.append(uid)
                self._created(uid, chs)
            elif "drop_table" in kinds:
                self._dropped(uid, chs)
            else:
                self._existing(uid, chs)

        # create_schema
        schemas = {}
        for uid in created:
            n = m.nodes[uid]
            db, schema = _g(n, "database"), _g(n, "schema")
            key = f"{db}.{schema}" if db else schema
            schemas[key] = (schema, db)
        for key in sorted(schemas):
            schema, db = schemas[key]
            self.entries.append(self._entry(B_SCHEMA, self._steps(
                self.dl.create_schema(schema, db), "create_schema", "additive", None,
                key, f"create schema {key}", []), None))

        if self.errors:
            raise PlanError(self.errors)

        ordered = self._ordered()

        # R-PLAN-012
        for e in ordered:
            if e["warn"]:
                message = self.dl.add_constraint_warning(*e["warn"])
                if message:
                    self.warnings.append(message)

        steps = []
        for e in ordered:
            for s in e["steps"]:
                s.index = len(steps) + 1
                s.phase = _PHASES[e["bucket"]]
                steps.append(s)

        summary = {"additive": 0, "safe": 0, "destructive": 0}
        for g in group_steps(steps):
            summary[g.classification] = summary.get(g.classification, 0) + 1

        selected = set(self.select) if self.select is not None else None
        enforcement = {u: self.modes[u] for u, _ in entities
                       if selected is None or u in selected}

        return Plan(
            metadata=mt.new_metadata(),
            project_name=_g(m, "project_name"),
            target_name=_g(m, "target_name"),
            adapter_type=_g(m, "adapter_type"),
            steps=steps,
            summary=summary,
            has_destructive=self.destructive,
            enforcement=enforcement,
            warnings=list(_g(cs, "warnings") or []) + self.warnings,
            unmanaged=sorted(list(_g(cs, "unmanaged") or []) + clash),
        )


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False,
         repo_root=None):
    deps = tuple(_load(name, repo_root) for name in
                 ("dialect_core", "diff_engine", "dependency_graph", "manifest_types"))
    try:
        aligned = deps[0].align_names(manifest, catalog, dialect)
    except ValueError as e:
        raise PlanError([str(e)]) from None
    manifest, dialect = aligned[0], aligned[1]
    return _Planner(deps, manifest, catalog, dialect, select).run(previous, strict, repo_root)


# ---------------------------------------------------------------------------
# Serialization and rendering
# ---------------------------------------------------------------------------

def plan_to_dict(p):
    return {
        "metadata": copy.deepcopy(p.metadata),
        "project_name": p.project_name,
        "target_name": p.target_name,
        "adapter_type": p.adapter_type,
        "steps": [{f.name: copy.deepcopy(getattr(s, f.name))
                   for f in dataclasses.fields(PlanStep)} for s in p.steps],
        "summary": dict(p.summary),
        "has_destructive": p.has_destructive,
        "enforcement": copy.deepcopy(p.enforcement),
        "warnings": list(p.warnings),
        "unmanaged": list(p.unmanaged),
    }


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
    version = (d.get("metadata") or {}).get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}; expected 1"])
    steps = []
    for s in d.get("steps") or []:
        values = {f.name: s.get(f.name) for f in dataclasses.fields(PlanStep)}
        values["reasons"] = list(s.get("reasons", []))
        steps.append(PlanStep(**values))
    return Plan(
        metadata=d.get("metadata"),
        project_name=d.get("project_name"),
        target_name=d.get("target_name"),
        adapter_type=d.get("adapter_type"),
        steps=steps,
        summary=d.get("summary") or {},
        has_destructive=d.get("has_destructive", False),
        enforcement=d.get("enforcement") or {},
        warnings=list(d.get("warnings") or []),
        unmanaged=list(d.get("unmanaged") or []),
    )


def group_steps(steps):
    runs = []
    for s in steps:
        key = (_g(s, "description"), _g(s, "kind"), _g(s, "classification"),
               _g(s, "unique_id"))
        if runs and runs[-1][0] == key:
            runs[-1][1].append(s)
        else:
            runs.append((key, [s]))
    groups = []
    for key, run in runs:
        first = _g(run[0], "index")
        last = _g(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(first=first, last=last, label=label, kind=key[1],
                                classification=key[2], unique_id=key[3],
                                description=key[0], steps=run))
    return groups


def render_sql(p):
    groups = group_steps(p.steps)
    counts = {"additive": 0, "safe": 0, "destructive": 0}
    for g in groups:
        counts[g.classification] = counts.get(g.classification, 0) + 1
    header = "\n".join([
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})",
        f"-- {counts['additive']} additive, {counts['safe']} safe, "
        f"{counts['destructive']} destructive",
    ])
    if not groups:
        return header + "\n\n-- no changes\n"
    blocks = []
    for g in groups:
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        for s in g.steps:
            lines.append(f"{_g(s, 'sql')};")
        blocks.append("\n".join(lines))
    return header + "\n\n" + "\n\n".join(blocks) + "\n"
