"""Migration planner: turns a manifest/catalog diff into an ordered, dialect-rendered plan."""

import copy
import dataclasses
import importlib.util
import itertools
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1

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
_PHASE_INDEX = {p: i for i, p in enumerate(PHASES)}

_INDEX_BLOCKING = {
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}

_ADD_CONSTRAINT_SUB = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}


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


# --------------------------------------------------------------------------
# helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _tool_root():
    p = Path(__file__).resolve().parent
    while True:
        if p.name == "gen":
            return p.parent
        if p.parent == p:
            return None
        p = p.parent


def _load(repo_root, slug, modname):
    base = Path(repo_root) / "gen" / slug if repo_root else None
    if base is None or not base.is_dir():
        base = _tool_root() / "gen" / slug
    path = base / f"{modname}.py"
    package = False
    if not path.is_file():
        path = base / modname / "__init__.py"
        package = True
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, str(path),
        submodule_search_locations=[str(path.parent)] if package else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _find_by_name(items, name):
    for item in items:
        if _get(item, "name") == name:
            return item
    for item in items:
        if str(_get(item, "name")).lower() == str(name).lower():
            return item
    return None


def _spelling(node):
    db = _get(node, "database")
    prefix = f"{db}." if db else ""
    return f"{prefix}{_get(node, 'schema')}.{_get(node, 'name')}"


def _change_dict(c):
    return {
        "kind": _get(c, "kind"),
        "column": _get(c, "column"),
        "constraint": _get(c, "constraint"),
        "constraint_kind": _get(c, "constraint_kind"),
        "detail": dict(_get(c, "detail") or {}),
        "message": _get(c, "message"),
    }


def _constraint(dialect, node, kind, name):
    if kind == "primary_key":
        return _get(node, "primary_key")
    if kind == "check":
        pool = list(_get(node, "checks")) + list(dialect.accepted_value_checks(node))
    elif kind == "unique":
        pool = list(_get(node, "unique_keys"))
    else:
        pool = list(_get(node, "foreign_keys"))
    return _find_by_name(pool, name)


def _rebuild_is_safe(tchanges, node):
    widens = set()
    for c in tchanges:
        d = _get(c, "detail") or {}
        if _get(c, "kind") == "add_constraint" and "widens" in d:
            widens.add(d["widens"])

    def identity(c):
        col = _find_by_name(_get(node, "columns"), _get(c, "column"))
        return bool(_get(col, "identity"))

    def trigger(c):
        k = _get(c, "kind")
        d = _get(c, "detail") or {}
        return ((k == "add_constraint" and "widens" in d)
                or (k == "add_column" and identity(c))
                or (k == "drop_constraint" and _get(c, "constraint_kind") == "foreign_key"))

    def allowed(c):
        k = _get(c, "kind")
        d = _get(c, "detail") or {}
        if k == "add_constraint":
            return "widens" in d
        if k == "drop_constraint":
            return d.get("name") in widens or _get(c, "constraint_kind") == "foreign_key"
        if k == "add_column":
            return not d.get("requires_empty_table") or identity(c)
        return k in ("alter_table_comment", "alter_column_comment")

    return any(trigger(c) for c in tchanges) and all(allowed(c) for c in tchanges)


def _resolve_opclass(name, method, index_name, opclasses, to_create):
    if name is None or "." in name:
        return name
    found = [o for o in opclasses
             if _get(o, "name") == name and _get(o, "method") == method]
    if any(_get(o, "is_visible") for o in found):
        return name
    if len(found) == 1:
        return f"{_get(found[0], 'schema')}.{name}"
    if found:
        listed = ", ".join(sorted(f"{_get(o, 'schema')}.{name}" for o in found))
        raise PlanError([
            f"operator class {name} of index {index_name} is in several schemas "
            f"({listed}); write the one you mean"
        ])
    schemas = {schema for _, schema in to_create}
    if to_create and len(schemas) == 1 and None not in schemas:
        return f"{next(iter(schemas))}.{name}"
    if to_create and schemas == {None}:
        return name
    raise PlanError([
        f"operator class {name} for method {method} of index {index_name} was not found; "
        "declare the extension that provides it in dmt_project.yml, "
        "or write its schema-qualified name"
    ])


# --------------------------------------------------------------------------
# plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False,
         repo_root=None):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    dg = _load(repo_root, "dependency-graph", "dependency_graph")
    de = _load(repo_root, "diff-engine", "diff_engine")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    Unsupported = dc.UnsupportedOperation

    try:
        aligned = dc.align_names(manifest, catalog, dialect)
    except ValueError as e:
        raise PlanError([str(e)])
    manifest, dialect = aligned[0], aligned[1]
    manifest = copy.deepcopy(manifest)

    # case clashes left out of the diffed catalog
    clash = []
    kept = {}
    for cuid, cnode in _get(catalog, "nodes").items():
        if (_get(cnode, "meta") or {}).get("case_clash"):
            clash.append(_spelling(cnode))
        else:
            kept[cuid] = cnode
    catalog = copy.copy(catalog)
    _set(catalog, "nodes", kept)
    cat_nodes = kept

    caps = dialect.capabilities
    dname = _get(caps, "dialect")
    defaults = _get(manifest, "defaults") or {}
    nodes = _get(manifest, "nodes")

    # enforcement and physical validation
    strict_val = bool(strict or defaults.get("strict_constraints", False))
    entities = [(uid, n) for uid, n in nodes.items() if _get(n, "resource_type") == "entity"]
    modes = {}
    problems = []
    phys_key = dialect.variant or dialect.name
    for uid, n in entities:
        res = dc.resolve_enforcement(n, caps, strict=strict_val)
        modes[uid] = dict(_get(res, "modes"))
        for msg in _get(res, "errors"):
            problems.append(f"{uid}: {msg}")
        for msg in dialect.validate_physical((_get(n, "physical") or {}).get(phys_key, {})):
            problems.append(f"{uid}: {msg}")
    if problems:
        raise PlanError(problems)

    seq = itertools.count()
    items = []

    def mk(phase, sub, k2, sqls, kind, cls, uid, rel, desc, reasons, warning=None, vname=None):
        return {
            "phase": phase, "sub": sub, "k2": k2, "seq": next(seq), "sqls": list(sqls),
            "kind": kind, "cls": cls, "uid": uid, "rel": rel, "desc": desc,
            "reasons": reasons, "warning": warning, "vname": vname,
        }

    # PostgreSQL extensions and index options
    planner_warnings = []
    platform = _get(manifest, "platform") or {}
    declared = platform.get("postgres", {}).get("extensions", [])
    cat_platform = _get(catalog, "platform")
    if dialect.name == "postgres":
        installed = (cat_platform or {}).get("postgres", {}).get("extensions", [])
        to_create = []
        for ext in declared:
            name, schema = _get(ext, "name"), _get(ext, "schema")
            found = [i for i in installed if str(_get(i, "name")).lower() == name.lower()]
            if not found:
                to_create.append((name, schema))
                continue
            actual = _get(found[0], "schema")
            if schema is not None and actual != schema:
                planner_warnings.append(
                    f"extension {name} is installed in schema {actual}, not {schema}; "
                    "dmt doesn't move it")
        for name, schema in to_create:
            if schema:
                sqls = list(dialect.create_schema(schema)) + list(dialect.create_extension(name, schema))
                desc = f"create extension {name} in schema {schema}"
            else:
                sqls = list(dialect.create_extension(name, None))
                desc = f"create extension {name}"
            if select is not None:
                desc += " (declared in dmt_project.yml, so created whatever --select selects)"
            items.append(mk("create_extension", 0, 0, sqls, "create_extension", "additive",
                            None, None, desc, []))
        if cat_platform is not None:
            opclasses = cat_platform.get("postgres", {}).get("opclasses", [])
            for uid, n in entities:
                for ix in _get(n, "indexes"):
                    pg = _get(ix, "postgres")
                    if pg is None:
                        continue
                    method = pg.get("method")
                    resolved = [
                        _resolve_opclass(oc, method, _get(ix, "name"), opclasses, to_create)
                        for oc in pg.get("opclass", [])
                    ]
                    _set(ix, "postgres", {**pg, "opclass": resolved})
    else:
        if declared:
            planner_warnings.append("extensions in dmt_project.yml are used only on PostgreSQL")
        for uid, n in entities:
            for ix in _get(n, "indexes"):
                if _get(ix, "postgres") is not None:
                    planner_warnings.append(
                        f"index {_get(ix, 'name')} of {mt.relation_key(n)}: its postgres "
                        f"options are not used on {dialect.name}")
                    _set(ix, "postgres", None)

    # diff
    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except Unsupported as e:
        raise PlanError([str(e)])
    dialect.bind(manifest)
    changes = list(_get(cs, "changes"))
    diff_warnings = list(_get(cs, "warnings"))
    unmanaged = sorted(list(_get(cs, "unmanaged")) + clash)

    if select is not None:
        selected = set(select)
        if any(_get(c, "kind") == "drop_table" for c in changes):
            planner_warnings.append("drop_table changes are skipped when selecting")
        changes = [c for c in changes
                   if _get(c, "kind") != "drop_table" and _get(c, "unique_id") in selected]

    validation = defaults.get("constraint_validation", "immediate")
    deferred_nv = validation == "deferred" and bool(_get(caps, "not_valid"))
    if validation == "deferred" and not _get(caps, "not_valid"):
        planner_warnings.append(
            f"constraint_validation: deferred is not supported on {dname}; "
            "constraints are checked when they are added")

    dep_idx = {uid: i for i, uid in enumerate(dg.deploy_order(manifest))}
    cyc_children = set()
    for entry in dg.cyclic_foreign_keys(manifest):
        cyc_children.add(entry[0])

    groups = {}
    for c in changes:
        groups.setdefault(_get(c, "unique_id"), []).append(c)

    add_index_keys = set()
    for c in changes:
        if _get(c, "kind") == "add_index":
            sch = _get(nodes[_get(c, "unique_id")], "schema")
            add_index_keys.add((str(sch).lower(), str(_get(c, "constraint")).lower()))

    errors = []
    rebuild_warnings = []

    def catalog_fk_drops(cat, uid):
        old = mt.relation_key(cat)
        out = []
        for fk in _get(cat, "foreign_keys"):
            fname = _get(fk, "name")
            out.append(mk("drop_constraint", 0, 0,
                          dialect.drop_constraint(cat, "foreign_key", fname),
                          "drop_constraint", "safe", uid, old,
                          f"drop foreign_key {fname} on {old}", []))
        return out

    def find_catalog(node, rename_from):
        probe = copy.copy(node)
        if rename_from is not None:
            _set(probe, "name", rename_from)
        key = mt.relation_key(probe)
        for cn in cat_nodes.values():
            if mt.relation_key(cn) == key:
                return cn
        for cn in cat_nodes.values():
            if mt.relation_key(cn).lower() == key.lower():
                return cn
        return None

    def render_change(c, uid, node, cat, tchanges, existing, rename_to, fk_flag):
        k = _get(c, "kind")
        d = _get(c, "detail") or {}
        cls = _get(c, "classification")
        rel = _get(c, "relation_key")
        desc = _get(c, "message")
        reasons = [_change_dict(c)]
        colname = _get(c, "column")
        cname = _get(c, "constraint")
        ck = _get(c, "constraint_kind")

        def one(phase, sub, k2, sqls, warning=None, vname=None):
            return [mk(phase, sub, k2, sqls, k, cls, uid, rel, desc, reasons, warning, vname)]

        if k == "create_table":
            return one("create_table", 0, dep_idx[uid],
                       dialect.create_table(node, modes[uid], foreign_keys=fk_flag))
        if k == "drop_table":
            return catalog_fk_drops(cat, uid) + one("drop", 2, 0, dialect.drop_table(cat))
        if k == "rename_table":
            return one("rename", 0, 0, dialect.rename_table(cat, d["to"]))
        if k == "rebuild_table":
            old = cat
            if rename_to is not None:
                old = copy.copy(cat)
                _set(old, "name", rename_to)
            out = catalog_fk_drops(cat, uid) if _get(caps, "drop_constraint") else []
            return out + one("rebuild", 0, dep_idx[uid],
                             dialect.rebuild_table(old, node, modes[uid]))
        if k == "rename_column":
            return one("rename", 1, 0, dialect.rename_column(node, d["from"], d["to"]))
        if k == "drop_column":
            return one("drop", 1, 0, dialect.drop_column(node, colname))
        if k == "drop_constraint":
            return one("drop_constraint", 0 if ck == "foreign_key" else 1, 0,
                       dialect.drop_constraint(cat, ck, d["name"]))
        if k == "drop_index":
            sch = str(_get(node, "schema")).lower()
            if (sch, str(d["name"]).lower()) in add_index_keys:
                return one("drop_constraint", 2, 0, dialect.drop_index(cat, d["name"]))
            return one("drop", 0, 0, dialect.drop_index(node, d["name"]))
        if k == "add_index":
            ix = _find_by_name(_get(node, "indexes"), cname)
            return one("index", 0, 0, dialect.create_index(node, ix))
        if k == "validate_constraint":
            return one("validate", 0, 0, dialect.validate_constraint(node, ck, d["name"]),
                       vname=d["name"])
        if k in ("grant", "revoke"):
            g = mt.Grant(privilege=d["privilege"], to=[d["role"]])
            render = dialect.grant if k == "grant" else dialect.revoke
            return one("metadata", 0, 0, render(node, g))
        if k == "alter_table_comment":
            return one("metadata", 0, 0, dialect.comment_table(node))
        if k == "add_constraint":
            kobj = _constraint(dialect, node, ck, cname)
            mode = modes[uid][cname]
            sub = _ADD_CONSTRAINT_SUB[ck]
            if existing and deferred_nv and ck in ("check", "foreign_key") and mode == "native":
                sqls = dialect.add_constraint(node, ck, kobj, mode, not_valid=True)
                new = mt.relation_key(node)
                extra = [mk("validate", 0, 0, dialect.validate_constraint(node, ck, cname),
                            "validate_constraint", "safe", uid, new,
                            f"validate {ck} {cname} on {new}", [], vname=cname)]
            else:
                sqls = dialect.add_constraint(node, ck, kobj, mode)
                extra = []
            warning = dialect.add_constraint_warning(node, ck, kobj, mode) if existing else None
            return one("add_constraint", sub, dep_idx[uid], sqls, warning=warning) + extra
        # column changes
        col = _find_by_name(_get(node, "columns"), colname)
        if k == "add_column":
            return one("alter_column", 0, dep_idx[uid], dialect.add_column(node, col))
        if k == "alter_column_type":
            target = _get(col, "name")
            renamed = any(
                _get(rc, "kind") == "rename_column"
                and str((_get(rc, "detail") or {}).get("to")).lower() == str(target).lower()
                for rc in tchanges)
            if renamed:
                target = _get(col, "renamed_from")
            old_col = _find_by_name(_get(cat, "columns"), target)
            return one("alter_column", 0, dep_idx[uid],
                       dialect.alter_column_type(node, col, old=old_col))
        if k == "alter_column_nullable":
            return one("alter_column", 0, dep_idx[uid], dialect.alter_column_nullable(node, col))
        if k == "alter_column_default":
            return one("alter_column", 0, dep_idx[uid], dialect.alter_column_default(node, col))
        if k == "alter_column_comment":
            return one("metadata", 0, 0, dialect.comment_column(node, col))
        return []

    created_nodes = []
    for key, tchanges in groups.items():
        first = tchanges[0]
        if _get(first, "kind") == "drop_table":
            cat = cat_nodes[key]
            try:
                staged = []
                for c in tchanges:
                    staged.extend(render_change(c, key, None, cat, tchanges, False, None, True))
                items.extend(staged)
            except Unsupported as e:
                errors.append(f"{mt.relation_key(cat)}: {e}")
            continue

        uid = key
        node = nodes[uid]
        new = mt.relation_key(node)
        if any(_get(c, "kind") == "create_table" for c in tchanges):
            created_nodes.append(node)
            cyclic = uid in cyc_children
            try:
                staged = []
                for c in tchanges:
                    staged.extend(render_change(c, uid, node, None, tchanges, False, None,
                                                not cyclic))
                items.extend(staged)
            except Unsupported as e:
                errors.append(f"{new}: {e}")
                continue
            if cyclic:
                for fk in _get(node, "foreign_keys"):
                    fname = _get(fk, "name")
                    mode = modes[uid][fname]
                    if mode not in ("native", "informational"):
                        continue
                    try:
                        sqls = dialect.add_constraint(node, "foreign_key", fk, mode)
                    except Unsupported:
                        errors.append(f"{fname}: foreign key cycle cannot be declared on "
                                      f"{dname}; set enforcement: test")
                        continue
                    items.append(mk("add_constraint", 3, dep_idx[uid], sqls, "add_constraint",
                                    "additive", uid, new, f"add foreign_key {fname} on {new}", []))
            continue

        # existing table
        rename_from = rename_to = None
        for c in tchanges:
            if _get(c, "kind") == "rename_table":
                d = _get(c, "detail") or {}
                rename_from, rename_to = d["from"], d["to"]
        cat = find_catalog(node, rename_from)
        rebuilt = any(_get(c, "kind") == "rebuild_table" for c in tchanges)
        staged = []
        failed = None
        for c in tchanges:
            try:
                staged.extend(render_change(c, uid, node, cat, tchanges, not rebuilt,
                                            rename_to, True))
            except Unsupported:
                failed = c
                break

        if failed is None:
            if _get(caps, "index_blocks_alter") and not rebuilt:
                needs = False
                for c in tchanges:
                    k = _get(c, "kind")
                    if k in _INDEX_BLOCKING:
                        needs = True
                    elif k == "add_column":
                        col = _find_by_name(_get(node, "columns"), _get(c, "column"))
                        needs = needs or not _get(col, "nullable")
                if needs:
                    staged = [it for it in staged if it["kind"] not in ("add_index", "drop_index")]
                    old = mt.relation_key(cat)
                    for ix in _get(cat, "indexes"):
                        iname = _get(ix, "name")
                        staged.append(mk("drop_constraint", 3, 0, dialect.drop_index(cat, iname),
                                         "drop_index", "safe", uid, old,
                                         f"drop index {iname} on {old}", []))
                    for ix in _get(node, "indexes"):
                        iname = _get(ix, "name")
                        staged.append(mk("index", 0, 0, dialect.create_index(node, ix),
                                         "add_index", "safe", uid, new,
                                         f"create index {iname} on {new}", []))
            items.extend(staged)
            continue

        # rebuild fallback (R-PLAN-005)
        fkind = _get(failed, "kind")
        if fkind == "drop_constraint" and _get(failed, "constraint_kind") == "foreign_key":
            listed = []
            for c in tchanges:
                if not (_get(c, "kind") == "drop_constraint"
                        and _get(c, "constraint_kind") == "foreign_key"):
                    continue
                cfk = _find_by_name(_get(cat, "foreign_keys"), (_get(c, "detail") or {})["name"])
                cols = list(_get(cfk, "columns"))
                ref_rel = str(_get(cfk, "ref_unique_id")).partition(".")[2]
                fname = _get(cfk, "name")
                for dfk in _get(node, "foreign_keys"):
                    ref_node = nodes.get(_get(dfk, "ref_unique_id"))
                    if ref_node is None:
                        continue
                    same_cols = [x.lower() for x in _get(dfk, "columns")] == [x.lower() for x in cols]
                    if same_cols and mt.relation_key(ref_node).lower() == ref_rel.lower():
                        fname = _get(dfk, "name")
                        break
                listed.append(f"{fname} ({', '.join(cols)}) to {ref_rel}")
            reason = (f"{dname} can't drop the foreign key {', '.join(listed)}, so the table "
                      "is recreated without it and every row is copied")
        else:
            reason = f"{fkind} not supported on {dname}"
        message = f"rebuild {new}: {reason} ({'; '.join(_get(c, 'message') for c in tchanges)})"
        cls = "safe" if _rebuild_is_safe(tchanges, node) else "destructive"
        try:
            staged = catalog_fk_drops(cat, uid) if _get(caps, "drop_constraint") else []
            staged.append(mk("rebuild", 0, dep_idx[uid],
                             dialect.rebuild_table(cat, node, modes[uid]),
                             "rebuild_table", cls, uid, new, message,
                             [_change_dict(c) for c in tchanges]))
        except Unsupported as e:
            errors.append(f"{new}: cannot rebuild on {dname}: {e}")
            continue
        items.extend(staged)
        rebuild_warnings.append(f"rebuilding {new}: {reason}")

    # schemas of created tables
    schemas = {}
    for node in created_nodes:
        db, sch = _get(node, "database"), _get(node, "schema")
        rel = f"{db}.{sch}" if db else sch
        schemas[rel] = (sch, db)
    for i, rel in enumerate(sorted(schemas)):
        sch, db = schemas[rel]
        items.append(mk("create_schema", 0, i, dialect.create_schema(sch, db), "create_schema",
                        "additive", None, rel, f"create schema {rel}", []))

    if errors:
        raise PlanError(errors)

    ordered = sorted((it for it in items if it["phase"] != "validate"),
                     key=lambda it: (_PHASE_INDEX[it["phase"]], it["sub"], it["k2"], it["seq"]))
    pos = {}
    for it in ordered:
        if it["phase"] == "add_constraint" and it["uid"] not in pos:
            pos[it["uid"]] = len(pos)
    ordered += sorted((it for it in items if it["phase"] == "validate"),
                      key=lambda it: (pos.get(it["uid"], len(pos)), it["vname"], it["seq"]))

    constraint_warnings = [it["warning"] for it in ordered if it["warning"]]

    steps = []
    for it in ordered:
        for sql in it["sqls"]:
            steps.append(PlanStep(
                index=len(steps) + 1, phase=it["phase"], kind=it["kind"],
                classification=it["cls"], unique_id=it["uid"], relation_key=it["rel"],
                sql=sql, description=it["desc"], reasons=copy.deepcopy(it["reasons"]),
            ))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for g in group_steps(steps):
        summary[g.classification] += 1

    enforcement = {uid: modes[uid] for uid, _ in entities if select is None or uid in select}

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_get(manifest, "project_name"),
        target_name=_get(manifest, "target_name"),
        adapter_type=_get(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=diff_warnings + planner_warnings + rebuild_warnings + constraint_warnings,
        unmanaged=unmanaged,
    )


# --------------------------------------------------------------------------
# grouping, rendering, I/O


def group_steps(steps):
    runs = []
    for s in steps:
        sig = (_get(s, "description"), _get(s, "kind"), _get(s, "classification"),
               _get(s, "unique_id"))
        if runs and runs[-1][0] == sig:
            runs[-1][1].append(s)
        else:
            runs.append((sig, [s]))
    groups = []
    for sig, run in runs:
        first, last = _get(run[0], "index"), _get(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(first=first, last=last, label=label, kind=sig[1],
                                classification=sig[2], unique_id=sig[3],
                                description=sig[0], steps=list(run)))
    return groups


def render_sql(p):
    s = p.summary
    header = (f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})\n"
              f"-- {s['additive']} additive, {s['safe']} safe, {s['destructive']} destructive")
    blocks = []
    for g in group_steps(p.steps):
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        lines.extend(f"{_get(st, 'sql')};" for st in g.steps)
        blocks.append("\n".join(lines))
    if not blocks:
        blocks = ["-- no changes"]
    return header + "\n\n" + "\n\n".join(blocks) + "\n"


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
    if version != SCHEMA_VERSION:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r} "
                         f"(expected {SCHEMA_VERSION})"])
    steps = [
        PlanStep(index=s["index"], phase=s["phase"], kind=s["kind"],
                 classification=s["classification"], unique_id=s["unique_id"],
                 relation_key=s["relation_key"], sql=s["sql"], description=s["description"],
                 reasons=s.get("reasons", []))
        for s in d["steps"]
    ]
    return Plan(
        metadata=d["metadata"], project_name=d["project_name"], target_name=d["target_name"],
        adapter_type=d["adapter_type"], steps=steps, summary=d["summary"],
        has_destructive=d["has_destructive"], enforcement=d["enforcement"],
        warnings=d["warnings"], unmanaged=d["unmanaged"],
    )
