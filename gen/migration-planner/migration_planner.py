"""Migration planner: turns the differences between a manifest and a target's
catalog into an ordered, dialect-rendered deployment plan."""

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
_RANK = {p: i for i, p in enumerate(PHASES)}

_BLOCKING = ("rename_table", "rename_column", "drop_column", "alter_column_type", "alter_column_nullable")

_DEPS = (
    ("dialect_core", "dialect-core"),
    ("dependency_graph", "dependency-graph"),
    ("diff_engine", "diff-engine"),
    ("manifest_types", "manifest-types"),
)


class PlanError(Exception):
    def __init__(self, messages):
        if isinstance(messages, str):
            messages = [messages]
        self.messages = list(messages)
        super().__init__("\n".join(self.messages))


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
    label: str = None
    kind: str = None
    classification: str = None
    unique_id: str = None
    description: str = None
    steps: list = field(default_factory=list)


# ---------------------------------------------------------------- helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return path
        path = parent


def _load(mod_name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, mod_name + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, mod_name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(mod_name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _deps(repo_root):
    return tuple(_load(name, slug, repo_root) for name, slug in _DEPS)


def _change(c, ci):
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
        "_ci": ci,
    }


def _reason(c):
    return {
        "kind": c["kind"],
        "column": c["column"],
        "constraint": c["constraint"],
        "constraint_kind": c["constraint_kind"],
        "detail": copy.deepcopy(c["detail"]),
        "message": c["message"],
    }


def _spelling(node):
    return ".".join(p for p in (_g(node, "database"), _g(node, "schema"), _g(node, "name")) if p)


def _column(node, name):
    return next(c for c in _g(node, "columns") if _g(c, "name").lower() == name.lower())


def _index(node, name):
    return next(i for i in _g(node, "indexes") if _g(i, "name") == name)


def _constraint(dialect, node, name):
    pool = [_g(node, "primary_key")]
    pool += list(_g(node, "unique_keys") or [])
    pool += list(_g(node, "foreign_keys") or [])
    pool += list(_g(node, "checks") or [])
    pool += list(dialect.accepted_value_checks(node))
    return next(k for k in pool if k is not None and _g(k, "name") == name)


def _cyclic_keys(items):
    keys = set()
    for item in items:
        if isinstance(item, (tuple, list)):
            uid, fk = item[0], item[1]
        else:
            uid, fk = _g(item, "unique_id"), _g(item, "name")
        if not isinstance(fk, str):
            fk = _g(fk, "name")
        keys.add((uid, fk))
    return keys


def _safe_rebuild(chs, d):
    def widening(c):
        return c["kind"] == "add_constraint" and bool(c["detail"].get("widens"))

    def identity(c):
        return c["kind"] == "add_column" and bool(_g(_column(d, c["column"]), "identity"))

    def fk_drop(c):
        return c["kind"] == "drop_constraint" and c["constraint_kind"] == "foreign_key"

    widened = {c["detail"]["widens"] for c in chs if widening(c)}

    def allowed(c):
        kind = c["kind"]
        if kind == "add_constraint":
            return widening(c)
        if kind == "drop_constraint":
            return fk_drop(c) or c["detail"].get("name") in widened
        if kind == "add_column":
            return not c["detail"].get("requires_empty_table") or identity(c)
        return kind in ("alter_table_comment", "alter_column_comment")

    trigger = any(widening(c) or identity(c) or fk_drop(c) for c in chs)
    return trigger and all(allowed(c) for c in chs)


class _Item:
    def __init__(self, phase, key, sqls, kind, classification, unique_id, relation_key,
                 description, reasons, warning=None, name=None):
        self.phase = phase
        self.key = (_RANK[phase],) + tuple(key)
        self.sqls = list(sqls)
        self.kind = kind
        self.classification = classification
        self.unique_id = unique_id
        self.relation_key = relation_key
        self.description = description
        self.reasons = reasons
        self.warning = warning
        self.name = name


# ---------------------------------------------------------------- plan


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    dc, dg, de, mt = _deps(repo_root)
    unsupported = dc.UnsupportedOperation
    rk = mt.relation_key

    try:
        aligned = dc.align_names(manifest, catalog, dialect)
    except ValueError as exc:
        raise PlanError([str(exc)]) from None
    manifest = copy.deepcopy(aligned[0])
    dialect = aligned[1]

    clash = []
    kept = {}
    for uid, node in _g(catalog, "nodes").items():
        if _g(_g(node, "meta") or {}, "case_clash"):
            clash.append(_spelling(node))
        else:
            kept[uid] = node
    catalog = copy.copy(catalog)
    _set(catalog, "nodes", kept)

    dialect.bind(manifest)
    caps = dialect.capabilities
    dname = _g(caps, "dialect")
    defaults = _g(manifest, "defaults") or {}
    nodes = _g(manifest, "nodes")
    entities = {uid: n for uid, n in nodes.items() if _g(n, "resource_type") == "entity"}

    # R-PLAN-001
    strict_v = bool(strict or defaults.get("strict_constraints", False))
    modes = {}
    errors = []
    for uid, node in entities.items():
        res = dc.resolve_enforcement(node, caps, strict=strict_v)
        modes[uid] = dict(_g(res, "modes") or {})
        for msg in _g(res, "errors") or []:
            errors.append(f"{uid}: {msg}")
        options = (_g(node, "physical") or {}).get(_g(dialect, "variant") or _g(dialect, "name"), {})
        for msg in dialect.validate_physical(options):
            errors.append(f"{uid}: {msg}")
    if errors:
        raise PlanError(errors)

    warnings = []
    items = []

    # R-PLAN-019 / R-PLAN-021
    is_pg = _g(dialect, "name") == "postgres"
    platform = _g(manifest, "platform") or {}
    declared = list((platform.get("postgres") or {}).get("extensions") or [])
    cat_platform = _g(catalog, "platform")
    cat_pg = (cat_platform or {}).get("postgres") or {}
    stored_schemas = cat_pg.get("schemas") if is_pg else None

    def schema_exists(schema):
        return stored_schemas is not None and dialect.stored_name(schema) in stored_schemas

    to_create = []
    if is_pg:
        installed = {_g(e, "name").lower(): _g(e, "schema") for e in cat_pg.get("extensions") or []}
        for ext in declared:
            name = _g(ext, "name")
            schema = _g(ext, "schema")
            if name.lower() in installed:
                actual = installed[name.lower()]
                if schema is not None and actual != dialect.stored_name(schema):
                    warnings.append(
                        f"extension {name} is installed in schema {actual}, not {schema}; dmt doesn't move it")
            else:
                to_create.append((name, schema))
        for i, (name, schema) in enumerate(to_create):
            if schema is None:
                sqls = dialect.create_extension(name, None)
            elif schema_exists(schema):
                sqls = dialect.create_extension(name, schema)
            else:
                sqls = list(dialect.create_schema(schema)) + list(dialect.create_extension(name, schema))
            desc = f"create extension {name}"
            if schema is not None:
                desc += f" in schema {schema}"
            if select is not None:
                desc += " (declared in dmt_project.yml, so created whatever --select selects)"
            items.append(_Item("create_extension", (0, i, 0, 0), sqls, "create_extension", "additive",
                               None, None, desc, []))
    else:
        if declared:
            warnings.append("extensions in dmt_project.yml are used only on PostgreSQL")
        for node in entities.values():
            for ix in _g(node, "indexes") or []:
                if _g(ix, "postgres") is not None:
                    _set(ix, "postgres", None)
                    warnings.append(f"index {_g(ix, 'name')} of {rk(node)}: its postgres options are not used "
                                    f"on {_g(dialect, 'name')}")

    # R-PLAN-020
    if is_pg and cat_platform is not None:
        opclasses = cat_pg.get("opclasses") or []
        ext_schemas = [s for _, s in to_create]

        def resolve(name, method, index_name):
            if name is None or "." in name:
                return name
            found = [o for o in opclasses if _g(o, "method") == method and _g(o, "name") == name]
            if any(_g(o, "is_visible") for o in found):
                return name
            if len(found) == 1:
                return f"{_g(found[0], 'schema')}.{name}"
            if found:
                listed = ", ".join(sorted(f"{_g(o, 'schema')}.{name}" for o in found))
                raise PlanError([f"operator class {name} of index {index_name} is in several schemas "
                                 f"({listed}); write the one you mean"])
            if ext_schemas:
                distinct = set(ext_schemas)
                if distinct == {None}:
                    return name
                if len(distinct) == 1:
                    return f"{ext_schemas[0]}.{name}"
                first = next(s for s in ext_schemas if s is not None)
                raise PlanError([f"operator class {name} of index {index_name} was not found, and the declared "
                                 f"extensions go into different schemas, so dmt can't tell which one provides "
                                 f"it; write the one you mean, such as {first}.{name}"])
            raise PlanError([f"operator class {name} for method {method} of index {index_name} was not found; "
                             f"declare the extension that provides it in dmt_project.yml, or write its "
                             f"schema-qualified name"])

        for node in entities.values():
            for ix in _g(node, "indexes") or []:
                pg = _g(ix, "postgres")
                if pg is None:
                    continue
                method = _g(pg, "method")
                resolved = [resolve(n, method, _g(ix, "name")) for n in _g(pg, "opclass") or []]
                new_pg = dict(pg)
                new_pg["opclass"] = resolved
                _set(ix, "postgres", new_pg)

    # R-PLAN-002
    try:
        cs = de.diff(manifest, catalog, dialect, modes, previous=previous, repo_root=repo_root)
    except unsupported as exc:
        raise PlanError([str(exc)]) from None
    dialect.bind(manifest)
    changes = [_change(c, i) for i, c in enumerate(_g(cs, "changes") or [])]
    diff_warnings = list(_g(cs, "warnings") or [])
    unmanaged = sorted(list(_g(cs, "unmanaged") or []) + clash)

    # R-PLAN-006
    if select is not None:
        selected = set(select)
        dropped = [c for c in changes if c["kind"] == "drop_table"]
        changes = [c for c in changes if c["kind"] != "drop_table" and c["unique_id"] in selected]
        if dropped:
            warnings.append("drop_table changes are skipped when selecting")

    # R-PLAN-013
    deferred = defaults.get("constraint_validation", "immediate") == "deferred"
    use_not_valid = deferred and bool(_g(caps, "not_valid"))
    if deferred and not _g(caps, "not_valid"):
        warnings.append(f"constraint_validation: deferred is not supported on {dname}; "
                        f"constraints are checked when they are added")

    by_table = {}
    for c in changes:
        by_table.setdefault(c["unique_id"], []).append(c)

    pos = {u: i for i, u in enumerate(dg.deploy_order(manifest))}
    cyc = _cyclic_keys(dg.cyclic_foreign_keys(manifest))
    cat_nodes = _g(catalog, "nodes")
    cat_exact = {}
    cat_lower = {}
    for node in cat_nodes.values():
        key = rk(node)
        cat_exact.setdefault(key, node)
        cat_lower.setdefault(key.lower(), node)

    add_index_keys = {((_g(entities[c["unique_id"]], "schema") or "").lower(), c["constraint"])
                      for c in changes if c["kind"] == "add_index"}

    def in_cycle(uid, fk):
        name = _g(fk, "name")
        return (uid, name) in cyc or (None, name) in cyc

    def find_cat(d, chs):
        ren = next((c for c in chs if c["kind"] == "rename_table"), None)
        probe = copy.copy(d)
        if ren is not None:
            _set(probe, "name", ren["detail"]["from"])
        key = rk(probe)
        return cat_exact.get(key) or cat_lower.get(key.lower())

    def fk_drops(cat, uid, ci):
        if not _g(caps, "drop_constraint"):
            return []
        old = rk(cat)
        out = []
        for j, fk in enumerate(_g(cat, "foreign_keys") or []):
            name = _g(fk, "name")
            out.append(_Item("drop_constraint", (0, 0, ci, j + 1),
                             dialect.drop_constraint(cat, "foreign_key", name), "drop_constraint", "safe",
                             uid, old, f"drop foreign_key {name} on {old}", []))
        return out

    def render(c, d, cat, uid, chs, existing_plain):
        kind = c["kind"]
        det = c["detail"]
        ci = c["_ci"]
        ck = c["constraint_kind"]

        def mk(phase, sub, sqls, primary=0, **extra):
            return _Item(phase, (sub, primary, ci, 0), sqls, kind, c["classification"], c["unique_id"],
                         c["relation_key"], c["message"], [_reason(c)], **extra)

        if kind == "create_table":
            fk_ok = not any(in_cycle(uid, fk) for fk in _g(d, "foreign_keys") or [])
            return [mk("create_table", 0, dialect.create_table(d, modes[uid], foreign_keys=fk_ok), pos[uid])]
        if kind == "drop_table":
            return fk_drops(cat, uid, ci) + [mk("drop", 2, dialect.drop_table(cat))]
        if kind == "rename_table":
            return [mk("rename", 0, dialect.rename_table(cat, det["to"]))]
        if kind == "rename_column":
            return [mk("rename", 1, dialect.rename_column(d, det["from"], det["to"]))]
        if kind == "add_column":
            return [mk("alter_column", 0, dialect.add_column(d, _column(d, c["column"])), pos[uid])]
        if kind == "alter_column_type":
            column = _column(d, c["column"])
            renames = {x["detail"]["to"].lower(): x["detail"]["from"] for x in chs if x["kind"] == "rename_column"}
            target = renames.get(_g(column, "name").lower(), _g(column, "name"))
            old_col = next((cc for cc in _g(cat, "columns") if _g(cc, "name").lower() == target.lower()), None)
            return [mk("alter_column", 0, dialect.alter_column_type(d, column, old=old_col), pos[uid])]
        if kind == "alter_column_nullable":
            return [mk("alter_column", 0, dialect.alter_column_nullable(d, _column(d, c["column"])), pos[uid])]
        if kind == "alter_column_default":
            return [mk("alter_column", 0, dialect.alter_column_default(d, _column(d, c["column"])), pos[uid])]
        if kind == "rebuild_table":
            old = cat
            ren = next((x for x in chs if x["kind"] == "rename_table"), None)
            if ren is not None:
                old = copy.copy(cat)
                _set(old, "name", ren["detail"]["to"])
            return fk_drops(cat, uid, ci) + [mk("rebuild", 0, dialect.rebuild_table(old, d, modes[uid]), pos[uid])]
        if kind == "add_constraint":
            name = c["constraint"]
            k = _constraint(dialect, d, name)
            mode = modes[uid][name]
            sub = 0 if ck in ("primary_key", "unique") else 1 if ck == "check" else 2
            out = []
            if existing_plain and use_not_valid and ck in ("check", "foreign_key") and mode == "native":
                sqls = dialect.add_constraint(d, ck, k, mode, not_valid=True)
                new = rk(d)
                out.append(_Item("validate", (0, 0, ci, 0), dialect.validate_constraint(d, ck, name),
                                 "validate_constraint", "safe", uid, new, f"validate {ck} {name} on {new}", [],
                                 name=name))
            else:
                sqls = dialect.add_constraint(d, ck, k, mode)
            warning = dialect.add_constraint_warning(d, ck, k, mode) if existing_plain else None
            return [mk("add_constraint", sub, sqls, warning=warning)] + out
        if kind == "drop_constraint":
            return [mk("drop_constraint", 0 if ck == "foreign_key" else 1,
                       dialect.drop_constraint(cat, ck, det["name"]))]
        if kind == "validate_constraint":
            return [mk("validate", 0, dialect.validate_constraint(d, ck, det["name"]), name=det["name"])]
        if kind == "add_index":
            return [mk("index", 0, dialect.create_index(d, _index(d, c["constraint"])))]
        if kind == "drop_index":
            if ((_g(d, "schema") or "").lower(), det["name"]) in add_index_keys:
                return [mk("drop_constraint", 2, dialect.drop_index(cat, det["name"]))]
            return [mk("drop", 0, dialect.drop_index(d, det["name"]))]
        if kind == "alter_table_comment":
            return [mk("metadata", 0, dialect.comment_table(d))]
        if kind == "alter_column_comment":
            return [mk("metadata", 0, dialect.comment_column(d, _column(d, c["column"])))]
        if kind == "grant":
            return [mk("metadata", 1, dialect.grant(d, mt.Grant(privilege=det["privilege"], to=[det["role"]])))]
        if kind == "revoke":
            return [mk("metadata", 2, dialect.revoke(d, mt.Grant(privilege=det["privilege"], to=[det["role"]])))]
        return [mk("drop", 1, dialect.drop_column(d, c["column"]))]

    def fk_text(c, d, cat):
        cfk = next(fk for fk in _g(cat, "foreign_keys") if _g(fk, "name") == c["detail"]["name"])
        cols = list(_g(cfk, "columns"))
        ref_key = _g(cfk, "ref_unique_id").split(".", 1)[1]
        label = _g(cfk, "name")
        for dfk in _g(d, "foreign_keys") or []:
            ref_node = nodes.get(_g(dfk, "ref_unique_id"))
            if (ref_node is not None
                    and [x.lower() for x in _g(dfk, "columns")] == [x.lower() for x in cols]
                    and rk(ref_node).lower() == ref_key.lower()):
                label = _g(dfk, "name")
                break
        return f"{label} ({', '.join(cols)}) to {ref_key}"

    for uid, chs in by_table.items():
        d = entities.get(uid)
        if d is None:
            cat = cat_nodes[uid]
            try:
                out = []
                for c in chs:
                    out += render(c, None, cat, uid, chs, False)
            except unsupported as exc:
                errors.append(f"{rk(cat)}: {exc}")
                continue
            items += out
            continue

        if any(c["kind"] == "create_table" for c in chs):
            try:
                out = []
                for c in chs:
                    out += render(c, d, None, uid, chs, False)
            except unsupported as exc:
                errors.append(f"{rk(d)}: {exc}")
                continue
            items += out
            fks = list(_g(d, "foreign_keys") or [])
            if any(in_cycle(uid, fk) for fk in fks):
                new = rk(d)
                ci = chs[0]["_ci"]
                for j, fk in enumerate(fks):
                    name = _g(fk, "name")
                    mode = modes[uid][name]
                    if mode in ("native", "informational"):
                        try:
                            sqls = dialect.add_constraint(d, "foreign_key", fk, mode)
                        except unsupported:
                            errors.append(f"{name}: foreign key cycle cannot be declared on {dname}; "
                                          f"set enforcement: test")
                            continue
                        items.append(_Item("add_constraint", (3, pos[uid], ci, j), sqls, "add_constraint",
                                           "additive", uid, new, f"add foreign_key {name} on {new}", []))
            continue

        cat = find_cat(d, chs)
        rebuilt = any(c["kind"] == "rebuild_table" for c in chs)
        blocks = bool(_g(caps, "index_blocks_alter")) and not rebuilt and any(
            c["kind"] in _BLOCKING
            or (c["kind"] == "add_column" and not _g(_column(d, c["column"]), "nullable"))
            for c in chs)
        out = []
        failed = None
        for c in chs:
            if blocks and c["kind"] in ("add_index", "drop_index"):
                continue
            try:
                out += render(c, d, cat, uid, chs, not rebuilt)
            except unsupported:
                failed = c
                break
        first_ci = chs[0]["_ci"]
        if failed is None:
            items += out
            if blocks:
                old = rk(cat)
                new = rk(d)
                for j, ix in enumerate(_g(cat, "indexes") or []):
                    name = _g(ix, "name")
                    items.append(_Item("drop_constraint", (3, 0, first_ci, j), dialect.drop_index(cat, name),
                                       "drop_index", "safe", uid, old, f"drop index {name} on {old}", []))
                for j, ix in enumerate(_g(d, "indexes") or []):
                    name = _g(ix, "name")
                    items.append(_Item("index", (1, 0, first_ci, j), dialect.create_index(d, ix),
                                       "add_index", "safe", uid, new, f"create index {name} on {new}", []))
            continue

        # R-PLAN-005 / R-PLAN-016
        key = rk(d)
        if failed["kind"] == "drop_constraint" and failed["constraint_kind"] == "foreign_key":
            texts = [fk_text(c, d, cat) for c in chs
                     if c["kind"] == "drop_constraint" and c["constraint_kind"] == "foreign_key"]
            reason = (f"{dname} can't drop the foreign key {', '.join(texts)}, so the table is recreated "
                      f"without it and every row is copied")
        else:
            reason = f"{failed['kind']} not supported on {dname}"
        classification = "safe" if _safe_rebuild(chs, d) else "destructive"
        message = f"rebuild {key}: {reason} ({'; '.join(c['message'] for c in chs)})"
        warnings.append(f"rebuilding {key}: {reason}")
        try:
            out = fk_drops(cat, uid, first_ci)
            out.append(_Item("rebuild", (0, pos[uid], first_ci, 0), dialect.rebuild_table(cat, d, modes[uid]),
                             "rebuild_table", classification, uid, key, message, [_reason(c) for c in chs]))
        except unsupported as exc:
            errors.append(f"{key}: cannot rebuild on {dname}: {exc}")
            continue
        items += out

    if errors:
        raise PlanError(errors)

    # create_schema (R-PLAN-003, R-PLAN-021)
    pairs = set()
    for uid, chs in by_table.items():
        if uid in entities and any(c["kind"] == "create_table" for c in chs):
            pairs.add((_g(entities[uid], "database"), _g(entities[uid], "schema")))
    for i, (db, schema) in enumerate(sorted(pairs, key=lambda p: (p[0] or "", p[1]))):
        if schema_exists(schema):
            continue
        key = f"{db}.{schema}" if db else schema
        items.append(_Item("create_schema", (0, i, 0, 0), dialect.create_schema(schema, db), "create_schema",
                           "additive", None, key, f"create schema {key}", []))

    main = sorted([it for it in items if it.phase != "validate"], key=lambda it: it.key)
    first_ac = {}
    for i, it in enumerate(main):
        if it.phase == "add_constraint":
            first_ac.setdefault(it.unique_id, i)
    validations = sorted([it for it in items if it.phase == "validate"],
                         key=lambda it: (first_ac.get(it.unique_id, len(main)), it.name))

    steps = []
    ac_warnings = []
    for it in main + validations:
        if it.warning:
            ac_warnings.append(it.warning)
        for sql in it.sqls:
            steps.append(PlanStep(index=len(steps) + 1, phase=it.phase, kind=it.kind,
                                  classification=it.classification, unique_id=it.unique_id,
                                  relation_key=it.relation_key, sql=sql, description=it.description,
                                  reasons=copy.deepcopy(it.reasons)))

    summary = {"additive": 0, "safe": 0, "destructive": 0}
    for group in group_steps(steps):
        summary[group.classification] += 1

    enforcement = {uid: modes[uid] for uid in entities if select is None or uid in set(select)}

    return Plan(
        metadata=mt.new_metadata(),
        project_name=_g(manifest, "project_name"),
        target_name=_g(manifest, "target_name"),
        adapter_type=_g(manifest, "adapter_type"),
        steps=steps,
        summary=summary,
        has_destructive=any(s.classification == "destructive" for s in steps),
        enforcement=enforcement,
        warnings=diff_warnings + warnings + ac_warnings,
        unmanaged=unmanaged,
    )


# ---------------------------------------------------------------- grouping and output


def group_steps(steps):
    runs = []
    for step in steps:
        sig = (_g(step, "description"), _g(step, "kind"), _g(step, "classification"), _g(step, "unique_id"))
        if runs and runs[-1][0] == sig:
            runs[-1][1].append(step)
        else:
            runs.append((sig, [step]))
    groups = []
    for sig, run in runs:
        first = _g(run[0], "index")
        last = _g(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(first=first, last=last, label=label, kind=sig[1], classification=sig[2],
                                unique_id=sig[3], description=sig[0], steps=run))
    return groups


def plan_to_dict(p):
    return {
        "metadata": copy.deepcopy(_g(p, "metadata")),
        "project_name": _g(p, "project_name"),
        "target_name": _g(p, "target_name"),
        "adapter_type": _g(p, "adapter_type"),
        "steps": [
            {
                "index": _g(s, "index"),
                "phase": _g(s, "phase"),
                "kind": _g(s, "kind"),
                "classification": _g(s, "classification"),
                "unique_id": _g(s, "unique_id"),
                "relation_key": _g(s, "relation_key"),
                "sql": _g(s, "sql"),
                "description": _g(s, "description"),
                "reasons": copy.deepcopy(_g(s, "reasons")),
            }
            for s in _g(p, "steps")
        ],
        "summary": dict(_g(p, "summary")),
        "has_destructive": _g(p, "has_destructive"),
        "enforcement": copy.deepcopy(_g(p, "enforcement")),
        "warnings": list(_g(p, "warnings")),
        "unmanaged": list(_g(p, "unmanaged")),
    }


def render_sql(p):
    summary = _g(p, "summary")
    header = (f"-- dmt plan for {_g(p, 'project_name')} on {_g(p, 'target_name')} ({_g(p, 'adapter_type')})\n"
              f"-- {summary['additive']} additive, {summary['safe']} safe, {summary['destructive']} destructive")
    blocks = [header]
    groups = group_steps(_g(p, "steps"))
    for group in groups:
        lines = [f"-- {group.label} {group.classification}: {group.description}"]
        lines += [f"{_g(s, 'sql')};" for s in group.steps]
        blocks.append("\n".join(lines))
    if not groups:
        blocks.append("-- no changes")
    return "\n\n".join(blocks) + "\n"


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
        data = json.load(fh)
    version = (data.get("metadata") or {}).get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"unsupported dmt_schema_version {version!r} in {path}; expected 1"])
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
        for s in data["steps"]
    ]
    return Plan(
        metadata=data["metadata"],
        project_name=data["project_name"],
        target_name=data["target_name"],
        adapter_type=data["adapter_type"],
        steps=steps,
        summary=data["summary"],
        has_destructive=data["has_destructive"],
        enforcement=data["enforcement"],
        warnings=data["warnings"],
        unmanaged=data["unmanaged"],
    )
