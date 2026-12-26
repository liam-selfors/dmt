"""Migration planner: turns the differences between a manifest and a target's
catalog into an ordered, dialect-rendered deployment plan."""

import copy
import dataclasses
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

_BLOCKING = frozenset(
    {"rename_table", "rename_column", "drop_column", "alter_column_type", "alter_column_nullable"}
)
_AC_SUB = {"primary_key": 0, "unique": 0, "check": 1, "foreign_key": 2}
_SELECT_SUFFIX = " (declared in dmt_project.yml, so created whatever --select selects)"


# --------------------------------------------------------------------------
# Public types
# --------------------------------------------------------------------------


class PlanError(Exception):
    def __init__(self, messages):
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


_STEP_FIELDS = [f.name for f in dataclasses.fields(PlanStep)]


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _set(obj, key, value):
    if isinstance(obj, dict):
        obj[key] = value
    else:
        setattr(obj, key, value)


def _named(items, name):
    return next((x for x in items or [] if _get(x, "name") == name), None)


def _reason(change):
    return {
        "kind": _get(change, "kind"),
        "column": _get(change, "column"),
        "constraint": _get(change, "constraint"),
        "constraint_kind": _get(change, "constraint_kind"),
        "detail": copy.deepcopy(_get(change, "detail") or {}),
        "message": _get(change, "message"),
    }


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent
    return os.path.dirname(here)


def _load(name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.join(base, name)]
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------
# Planner
# --------------------------------------------------------------------------


class _Planner:
    def __init__(self, repo_root):
        self.repo_root = repo_root
        self.dc = _load("dialect_core", "dialect-core", repo_root)
        self.dg = _load("dependency_graph", "dependency-graph", repo_root)
        self.de = _load("diff_engine", "diff-engine", repo_root)
        self.mt = _load("manifest_types", "manifest-types", repo_root)
        self.unsupported = self.dc.UnsupportedOperation
        self.errors = []
        self.warnings = []
        self.units = []
        self.seq = 0
        self.rank = {}

    # ---- entry ----------------------------------------------------------

    def run(self, manifest, catalog, dialect, previous, select, strict):
        try:
            aligned = self.dc.align_names(manifest, catalog, dialect)
        except ValueError as exc:
            raise PlanError([str(exc)]) from None
        self.manifest = copy.deepcopy(aligned[0])
        self.dialect = aligned[1]
        self.caps = self.dialect.capabilities
        self.dname = _get(self.caps, "dialect")
        self.nodes = _get(self.manifest, "nodes") or {}
        entities = [
            (uid, n) for uid, n in self.nodes.items() if _get(n, "resource_type") == "entity"
        ]
        defaults = _get(self.manifest, "defaults") or {}
        self.modes = self._enforcement(
            entities, strict or bool(defaults.get("strict_constraints", False))
        )

        cat_pg = (_get(catalog, "platform") or {}).get("postgres") or {}
        self.schema_list = cat_pg.get("schemas") if self.dialect.name == "postgres" else None
        self._platform(entities, catalog, cat_pg, select)

        kept, clash = self._split_catalog(catalog)
        diffed = copy.copy(catalog)
        _set(diffed, "nodes", kept)
        try:
            cs = self.de.diff(
                self.manifest, diffed, self.dialect, self.modes,
                previous=previous, repo_root=self.repo_root,
            )
        except self.unsupported as exc:
            raise PlanError([str(exc)]) from None
        changes = list(_get(cs, "changes") or [])
        diff_warnings = list(_get(cs, "warnings") or [])
        unmanaged = sorted(list(_get(cs, "unmanaged") or []) + clash)

        if select is not None:
            selected = set(select)
            if any(_get(c, "kind") == "drop_table" for c in changes):
                self.warnings.append("drop_table changes are skipped when selecting")
            changes = [
                c for c in changes
                if _get(c, "kind") != "drop_table" and _get(c, "unique_id") in selected
            ]
            enforcement = {u: m for u, m in self.modes.items() if u in selected}
        else:
            enforcement = dict(self.modes)

        deferred = defaults.get("constraint_validation", "immediate") == "deferred"
        self.not_valid = deferred and bool(_get(self.caps, "not_valid"))
        if deferred and not self.not_valid:
            self.warnings.append(
                f"constraint_validation: deferred is not supported on {self.dname}; "
                "constraints are checked when they are added"
            )

        self.dialect.bind(self.manifest)
        self._prepare(kept, changes)
        self._schemas(changes)

        groups = {}
        for c in changes:
            groups.setdefault(_get(c, "unique_id"), []).append(c)
        for uid, chs in groups.items():
            kinds = {_get(c, "kind") for c in chs}
            if "drop_table" in kinds:
                self.units.extend(self._dropped(uid, chs))
            elif "create_table" in kinds:
                self.units.extend(self._created(uid, chs))
            else:
                self.units.extend(self._existing(uid, chs))

        if self.errors:
            raise PlanError(self.errors)

        steps = []
        for u in self._order():
            if u["warn"]:
                self.warnings.append(u["warn"])
            for sql in u["sql"]:
                steps.append(PlanStep(
                    index=len(steps) + 1,
                    phase=u["phase"],
                    kind=u["kind"],
                    classification=u["classification"],
                    unique_id=u["unique_id"],
                    relation_key=u["relation_key"],
                    sql=sql,
                    description=u["description"],
                    reasons=copy.deepcopy(u["reasons"]),
                ))

        summary = {"additive": 0, "safe": 0, "destructive": 0}
        for g in group_steps(steps):
            summary[g.classification] += 1

        return Plan(
            metadata=self.mt.new_metadata(),
            project_name=_get(self.manifest, "project_name"),
            target_name=_get(self.manifest, "target_name"),
            adapter_type=_get(self.manifest, "adapter_type"),
            steps=steps,
            summary=summary,
            has_destructive=any(s.classification == "destructive" for s in steps),
            enforcement=enforcement,
            warnings=diff_warnings + self.warnings,
            unmanaged=unmanaged,
        )

    # ---- enforcement and physical options (R-PLAN-001) -------------------

    def _enforcement(self, entities, strict):
        modes = {}
        errors = []
        key = _get(self.dialect, "variant") or self.dialect.name
        for uid, node in entities:
            res = self.dc.resolve_enforcement(node, self.caps, strict=strict)
            modes[uid] = dict(_get(res, "modes") or {})
            msgs = list(_get(res, "errors") or [])
            msgs += list(self.dialect.validate_physical((_get(node, "physical") or {}).get(key, {})))
            errors.extend(f"{uid}: {m}" for m in msgs)
        if errors:
            raise PlanError(errors)
        return modes

    # ---- platform: extensions and opclasses (R-PLAN-019/020/021) --------

    def _schema_exists(self, schema):
        return self.schema_list is not None and (
            schema in self.schema_list or self.dialect.fold_identifier(schema) in self.schema_list
        )

    def _platform(self, entities, catalog, cat_pg, select):
        dialect = self.dialect
        declared = (
            ((_get(self.manifest, "platform") or {}).get("postgres") or {}).get("extensions") or []
        )
        if dialect.name != "postgres":
            if declared:
                self.warnings.append("extensions in dmt_project.yml are used only on PostgreSQL")
            for _uid, node in entities:
                for idx in _get(node, "indexes") or []:
                    if _get(idx, "postgres") is not None:
                        _set(idx, "postgres", None)
                        self.warnings.append(
                            f"index {_get(idx, 'name')} of {self.mt.relation_key(node)}: "
                            f"its postgres options are not used on {dialect.name}"
                        )
            return
        installed = {
            str(_get(e, "name")).lower(): _get(e, "schema") for e in cat_pg.get("extensions") or []
        }
        to_create = []
        for ext in declared:
            name, schema = _get(ext, "name"), _get(ext, "schema")
            if name.lower() in installed:
                actual = installed[name.lower()]
                if schema is not None and actual not in (schema, dialect.fold_identifier(schema)):
                    self.warnings.append(
                        f"extension {name} is installed in schema {actual}, not {schema}; "
                        "dmt doesn't move it"
                    )
                continue
            to_create.append(ext)
            description = f"create extension {name}"
            if schema is not None:
                description += f" in schema {schema}"
            if select is not None:
                description += _SELECT_SUFFIX
            self.units.append(self._unit(
                "create_extension", 0, "create_extension", "additive", None, None,
                description, [], self._extension_sql(name, schema),
            ))
        if _get(catalog, "platform") is not None:
            ops = cat_pg.get("opclasses") or []
            for _uid, node in entities:
                for idx in _get(node, "indexes") or []:
                    pg = _get(idx, "postgres")
                    if not pg:
                        continue
                    method = pg.get("method")
                    resolved = [
                        self._opclass(o, method, _get(idx, "name"), ops, to_create)
                        for o in pg.get("opclass") or []
                    ]
                    new = dict(pg)
                    new["opclass"] = resolved
                    _set(idx, "postgres", new)

    def _extension_sql(self, name, schema):
        d = self.dialect
        if schema is None:
            return list(d.create_extension(name, None))
        if self._schema_exists(schema):
            return list(d.create_extension(name, schema))
        return list(d.create_schema(schema)) + list(d.create_extension(name, schema))

    def _opclass(self, name, method, index, ops, to_create):
        if name is None or "." in name:
            return name
        found = [r for r in ops if _get(r, "name") == name and _get(r, "method") == method]
        if any(_get(r, "is_visible") for r in found):
            return name
        if len(found) == 1:
            return f"{_get(found[0], 'schema')}.{name}"
        if found:
            listed = ", ".join(f"{_get(r, 'schema')}.{name}" for r in found)
            raise PlanError([
                f"operator class {name} of index {index} is in several schemas ({listed}); "
                "write the one you mean"
            ])
        if not to_create:
            raise PlanError([
                f"operator class {name} for method {method} of index {index} was not found; "
                "declare the extension that provides it in dmt_project.yml, "
                "or write its schema-qualified name"
            ])
        schemas = [_get(e, "schema") for e in to_create]
        if all(s is None for s in schemas):
            return name
        if len(set(schemas)) == 1:
            return f"{schemas[0]}.{name}"
        first = next(s for s in schemas if s is not None)
        raise PlanError([
            f"operator class {name} of index {index} was not found, and the declared "
            "extensions go into different schemas, so dmt can't tell which one provides it; "
            f"write the one you mean, such as {first}.{name}"
        ])

    # ---- catalog (R-PLAN-018) -------------------------------------------

    def _split_catalog(self, catalog):
        kept, clash = {}, []
        for uid, cn in (_get(catalog, "nodes") or {}).items():
            if (_get(cn, "meta") or {}).get("case_clash"):
                parts = (_get(cn, "database"), _get(cn, "schema"), _get(cn, "name"))
                clash.append(".".join(p for p in parts if p))
            else:
                kept[uid] = cn
        return kept, clash

    def _prepare(self, kept, changes):
        self.rank = {u: i for i, u in enumerate(self.dg.deploy_order(self.manifest))}
        self.cyclic = {
            item[0] if isinstance(item, (tuple, list)) else _get(item, "unique_id")
            for item in self.dg.cyclic_foreign_keys(self.manifest)
        }
        self.kept = kept
        self.exact, self.folded = {}, {}
        for cn in kept.values():
            k = self.mt.relation_key(cn)
            self.exact.setdefault(k, cn)
            self.folded.setdefault(k.lower(), cn)
        self.renames = {}
        self.col_renames = {}
        self.added_indexes = set()
        for c in changes:
            kind = _get(c, "kind")
            uid = _get(c, "unique_id")
            detail = _get(c, "detail") or {}
            if kind == "rename_table":
                self.renames[uid] = detail
            elif kind == "rename_column":
                self.col_renames[(uid, str(detail.get("to")).lower())] = detail.get("from")
            elif kind == "add_index":
                self.added_indexes.add(self._index_key(uid, _get(c, "constraint")))

    def _index_key(self, uid, name):
        return ((_get(self.nodes[uid], "schema") or "").lower(), str(name).lower())

    def _cat_of(self, uid):
        node = self.nodes[uid]
        renamed = self.renames.get(uid)
        if renamed is not None:
            node = copy.copy(node)
            _set(node, "name", renamed.get("from"))
        k = self.mt.relation_key(node)
        return self.exact.get(k) or self.folded.get(k.lower())

    # ---- units ----------------------------------------------------------

    def _unit(self, phase, sub, kind, classification, unique_id, relation_key,
              description, reasons, sql, name=None, warn=None):
        self.seq += 1
        return {
            "phase": phase, "sub": sub,
            "rank": self.rank.get(unique_id, len(self.rank)), "seq": self.seq,
            "kind": kind, "classification": classification, "unique_id": unique_id,
            "relation_key": relation_key, "description": description,
            "reasons": reasons, "sql": list(sql), "name": name, "warn": warn,
        }

    def _cunit(self, c, phase, sub, sql, name=None, warn=None):
        return self._unit(
            phase, sub, _get(c, "kind"), _get(c, "classification"), _get(c, "unique_id"),
            _get(c, "relation_key"), _get(c, "message"), [_reason(c)], sql, name=name, warn=warn,
        )

    def _schemas(self, changes):
        found = {}
        for c in changes:
            if _get(c, "kind") == "create_table":
                node = self.nodes[_get(c, "unique_id")]
                schema, db = _get(node, "schema"), _get(node, "database")
                found[f"{db}.{schema}" if db else schema] = (schema, db)
        for rk in sorted(found):
            schema, db = found[rk]
            if self._schema_exists(schema):
                continue
            self.units.append(self._unit(
                "create_schema", 0, "create_schema", "additive", None, rk,
                f"create schema {rk}", [], self.dialect.create_schema(schema, db),
            ))

    def _fk_drops(self, uid, cn):
        if not _get(self.caps, "drop_constraint"):
            return []
        old = self.mt.relation_key(cn)
        return [
            self._unit(
                "drop_constraint", 0, "drop_constraint", "safe", uid, old,
                f"drop foreign_key {_get(fk, 'name')} on {old}", [],
                self.dialect.drop_constraint(cn, "foreign_key", _get(fk, "name")),
            )
            for fk in _get(cn, "foreign_keys") or []
        ]

    # ---- tables ---------------------------------------------------------

    def _dropped(self, uid, chs):
        cn = self.kept[uid]
        try:
            out = self._fk_drops(uid, cn)
            out += [self._cunit(c, "drop", 2, self.dialect.drop_table(cn)) for c in chs]
        except self.unsupported as exc:
            self.errors.append(f"{_get(chs[0], 'relation_key')}: {exc}")
            return []
        return out

    def _created(self, uid, chs):
        node = self.nodes[uid]
        modes = self.modes.get(uid, {})
        cyclic = uid in self.cyclic
        out = []
        try:
            for c in chs:
                if _get(c, "kind") == "create_table":
                    out.append(self._cunit(
                        c, "create_table", 0,
                        self.dialect.create_table(node, modes, foreign_keys=not cyclic),
                    ))
                else:
                    out.extend(self._render(c, node, None, modes, False))
        except self.unsupported as exc:
            self.errors.append(f"{_get(chs[0], 'relation_key')}: {exc}")
            return []
        if cyclic:
            out.extend(self._deferred_fks(uid, node, modes))
        return out

    def _deferred_fks(self, uid, node, modes):
        out = []
        new = self.mt.relation_key(node)
        for fk in _get(node, "foreign_keys") or []:
            name = _get(fk, "name")
            mode = modes.get(name)
            if mode not in ("native", "informational"):
                continue
            try:
                sql = self.dialect.add_constraint(node, "foreign_key", fk, mode)
            except self.unsupported:
                self.errors.append(
                    f"{name}: foreign key cycle cannot be declared on {self.dname}; "
                    "set enforcement: test"
                )
                continue
            out.append(self._unit(
                "add_constraint", 3, "add_constraint", "additive", uid, new,
                f"add foreign_key {name} on {new}", [], sql,
            ))
        return out

    def _blocks(self, node, chs):
        kinds = [_get(c, "kind") for c in chs]
        if "rebuild_table" in kinds:
            return False
        columns = _get(node, "columns") or []
        return any(
            _get(c, "kind") in _BLOCKING
            or (
                _get(c, "kind") == "add_column"
                and not _get(_named(columns, _get(c, "column")), "nullable", True)
            )
            for c in chs
        )

    def _existing(self, uid, chs):
        node = self.nodes[uid]
        cn = self._cat_of(uid)
        modes = self.modes.get(uid, {})
        blocked = bool(_get(self.caps, "index_blocks_alter")) and self._blocks(node, chs)
        out = []
        current = None
        try:
            for c in chs:
                current = c
                if blocked and _get(c, "kind") in ("add_index", "drop_index"):
                    continue
                out.extend(self._render(c, node, cn, modes, True))
            if blocked:
                old = self.mt.relation_key(cn)
                new = self.mt.relation_key(node)
                current = {"kind": "drop_index"}
                for idx in _get(cn, "indexes") or []:
                    name = _get(idx, "name")
                    out.append(self._unit(
                        "drop_constraint", 3, "drop_index", "safe", uid, old,
                        f"drop index {name} on {old}", [], self.dialect.drop_index(cn, name),
                    ))
                current = {"kind": "add_index"}
                for idx in _get(node, "indexes") or []:
                    out.append(self._unit(
                        "index", 0, "add_index", "safe", uid, new,
                        f"create index {_get(idx, 'name')} on {new}", [],
                        self.dialect.create_index(node, idx),
                    ))
        except self.unsupported:
            return self._fallback(uid, node, cn, modes, chs, current)
        return out

    def _render(self, c, node, cn, modes, existing):
        d = self.dialect
        kind = _get(c, "kind")
        detail = _get(c, "detail") or {}
        uid = _get(c, "unique_id")
        kc = _get(c, "constraint_kind")
        column = _named(_get(node, "columns"), _get(c, "column"))
        if kind == "rename_table":
            return [self._cunit(c, "rename", 0, d.rename_table(cn, detail.get("to")))]
        if kind == "rename_column":
            return [self._cunit(
                c, "rename", 1, d.rename_column(node, detail.get("from"), detail.get("to"))
            )]
        if kind == "add_column":
            return [self._cunit(c, "alter_column", 0, d.add_column(node, column))]
        if kind == "alter_column_type":
            old = self._old_column(uid, column, cn)
            return [self._cunit(c, "alter_column", 0, d.alter_column_type(node, column, old=old))]
        if kind == "alter_column_nullable":
            return [self._cunit(c, "alter_column", 0, d.alter_column_nullable(node, column))]
        if kind == "alter_column_default":
            return [self._cunit(c, "alter_column", 0, d.alter_column_default(node, column))]
        if kind == "drop_column":
            return [self._cunit(c, "drop", 1, d.drop_column(node, _get(c, "column")))]
        if kind == "rebuild_table":
            old = cn
            renamed = self.renames.get(uid)
            if renamed is not None:
                old = copy.copy(cn)
                _set(old, "name", renamed.get("to"))
            return self._fk_drops(uid, cn) + [
                self._cunit(c, "rebuild", 0, d.rebuild_table(old, node, modes))
            ]
        if kind == "add_constraint":
            return self._add_constraint(c, node, modes, existing)
        if kind == "drop_constraint":
            sub = 0 if kc == "foreign_key" else 1
            return [self._cunit(c, "drop_constraint", sub, d.drop_constraint(cn, kc, detail.get("name")))]
        if kind == "validate_constraint":
            return [self._cunit(
                c, "validate", 0, d.validate_constraint(node, kc, detail.get("name")),
                name=detail.get("name"),
            )]
        if kind == "add_index":
            idx = _named(_get(node, "indexes"), _get(c, "constraint"))
            return [self._cunit(c, "index", 0, d.create_index(node, idx))]
        if kind == "drop_index":
            name = detail.get("name")
            if self._index_key(uid, name) in self.added_indexes:
                return [self._cunit(c, "drop_constraint", 2, d.drop_index(cn, name))]
            return [self._cunit(c, "drop", 0, d.drop_index(node, name))]
        if kind == "alter_table_comment":
            return [self._cunit(c, "metadata", 0, d.comment_table(node))]
        if kind == "alter_column_comment":
            return [self._cunit(c, "metadata", 0, d.comment_column(node, column))]
        grant = self.mt.Grant(privilege=detail.get("privilege"), to=[detail.get("role")])
        return [self._cunit(c, "metadata", 0, getattr(d, kind)(node, grant))]

    def _old_column(self, uid, column, cn):
        target = str(_get(column, "name"))
        target = str(self.col_renames.get((uid, target.lower()), target))
        return next(
            (x for x in _get(cn, "columns") or [] if str(_get(x, "name")).lower() == target.lower()),
            None,
        )

    def _add_constraint(self, c, node, modes, existing):
        d = self.dialect
        kc = _get(c, "constraint_kind")
        name = _get(c, "constraint")
        mode = modes.get(name)
        pk = _get(node, "primary_key")
        candidates = (
            ([pk] if pk is not None else [])
            + list(_get(node, "unique_keys") or [])
            + list(_get(node, "foreign_keys") or [])
            + list(_get(node, "checks") or [])
            + list(d.accepted_value_checks(node))
        )
        obj = _named(candidates, name)
        not_valid = existing and self.not_valid and kc in ("check", "foreign_key") and mode == "native"
        if not_valid:
            sql = d.add_constraint(node, kc, obj, mode, not_valid=True)
        else:
            sql = d.add_constraint(node, kc, obj, mode)
        warn = d.add_constraint_warning(node, kc, obj, mode) if existing else None
        out = [self._cunit(c, "add_constraint", _AC_SUB.get(kc, 0), sql, warn=warn)]
        if not_valid:
            new = self.mt.relation_key(node)
            out.append(self._unit(
                "validate", 0, "validate_constraint", "safe", _get(c, "unique_id"), new,
                f"validate {kc} {name} on {new}", [], d.validate_constraint(node, kc, name),
                name=name,
            ))
        return out

    # ---- rebuild fallback (R-PLAN-005/016) -------------------------------

    def _fallback(self, uid, node, cn, modes, chs, raised):
        rk = _get(chs[0], "relation_key")
        if _get(raised, "kind") == "drop_constraint" and _get(raised, "constraint_kind") == "foreign_key":
            fks = ", ".join(
                self._describe_fk(node, cn, c) for c in chs
                if _get(c, "kind") == "drop_constraint" and _get(c, "constraint_kind") == "foreign_key"
            )
            reason = (
                f"{self.dname} can't drop the foreign key {fks}, "
                "so the table is recreated without it and every row is copied"
            )
        else:
            reason = f"{_get(raised, 'kind')} not supported on {self.dname}"
        message = f"rebuild {rk}: {reason} ({'; '.join(_get(c, 'message') for c in chs)})"
        classification = "safe" if self._rebuild_safe(node, chs) else "destructive"
        reasons = [_reason(c) for c in chs]
        try:
            out = self._fk_drops(uid, cn)
            out.append(self._unit(
                "rebuild", 0, "rebuild_table", classification, uid, rk, message, reasons,
                self.dialect.rebuild_table(cn, node, modes),
            ))
        except self.unsupported as exc:
            self.errors.append(f"{rk}: cannot rebuild on {self.dname}: {exc}")
            return []
        self.warnings.append(f"rebuilding {rk}: {reason}")
        return out

    def _describe_fk(self, node, cn, c):
        cfk = _named(_get(cn, "foreign_keys"), (_get(c, "detail") or {}).get("name"))
        cols = list(_get(cfk, "columns") or [])
        ref = str(_get(cfk, "ref_unique_id")).partition(".")[2]
        name = _get(cfk, "name")
        lowered = [str(x).lower() for x in cols]
        for dfk in _get(node, "foreign_keys") or []:
            target = self.nodes.get(_get(dfk, "ref_unique_id"))
            if (
                target is not None
                and [str(x).lower() for x in _get(dfk, "columns") or []] == lowered
                and self.mt.relation_key(target).lower() == ref.lower()
            ):
                name = _get(dfk, "name")
                break
        return f"{name} ({', '.join(cols)}) to {ref}"

    def _rebuild_safe(self, node, chs):
        columns = _get(node, "columns") or []

        def detail(c):
            return _get(c, "detail") or {}

        def identity(c):
            return bool(_get(_named(columns, _get(c, "column")), "identity", False))

        def widening(c):
            return _get(c, "kind") == "add_constraint" and bool(detail(c).get("widens"))

        widens = {detail(c).get("widens") for c in chs if widening(c)}

        def fk_drop(c):
            return _get(c, "kind") == "drop_constraint" and _get(c, "constraint_kind") == "foreign_key"

        def trigger(c):
            return widening(c) or (_get(c, "kind") == "add_column" and identity(c)) or fk_drop(c)

        def allowed(c):
            kind = _get(c, "kind")
            return (
                widening(c)
                or (kind == "drop_constraint" and (detail(c).get("name") in widens or fk_drop(c)))
                or (kind == "add_column" and (not detail(c).get("requires_empty_table") or identity(c)))
                or kind in ("alter_table_comment", "alter_column_comment")
            )

        return any(trigger(c) for c in chs) and all(allowed(c) for c in chs)

    # ---- ordering (R-PLAN-003) -----------------------------------------

    def _order(self):
        main = sorted(
            (u for u in self.units if u["phase"] != "validate"),
            key=lambda u: (PHASES.index(u["phase"]), u["sub"], u["rank"], u["seq"]),
        )
        first = {}
        for i, u in enumerate(main):
            if u["phase"] == "add_constraint":
                first.setdefault(u["unique_id"], i)
        validate = sorted(
            (u for u in self.units if u["phase"] == "validate"),
            key=lambda u: (first.get(u["unique_id"], len(main) + u["rank"]), str(u["name"]), u["seq"]),
        )
        return main + validate


# --------------------------------------------------------------------------
# Library functions
# --------------------------------------------------------------------------


def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):
    return _Planner(repo_root).run(manifest, catalog, dialect, previous, select, strict)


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
        raise PlanError([f"{path}: plan file not found"])
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    metadata = data.get("metadata") or {}
    version = metadata.get("dmt_schema_version")
    if version != 1:
        raise PlanError([f"{path}: unsupported dmt_schema_version {version!r}"])
    steps = [
        PlanStep(
            **{k: s.get(k) for k in _STEP_FIELDS if k != "reasons"},
            reasons=s.get("reasons", []),
        )
        for s in data.get("steps", [])
    ]
    return Plan(
        metadata=metadata,
        project_name=data.get("project_name"),
        target_name=data.get("target_name"),
        adapter_type=data.get("adapter_type"),
        steps=steps,
        summary=data.get("summary", {}),
        has_destructive=data.get("has_destructive", False),
        enforcement=data.get("enforcement", {}),
        warnings=data.get("warnings", []),
        unmanaged=data.get("unmanaged", []),
    )


def group_steps(steps):
    runs = []
    for step in steps:
        sig = tuple(_get(step, k) for k in ("description", "kind", "classification", "unique_id"))
        if runs and runs[-1][0] == sig:
            runs[-1][1].append(step)
        else:
            runs.append((sig, [step]))
    groups = []
    for sig, run in runs:
        first, last = _get(run[0], "index"), _get(run[-1], "index")
        label = f"[{first}]" if len(run) == 1 else f"[{first}-{last}]"
        groups.append(StepGroup(
            first=first, last=last, label=label, kind=sig[1], classification=sig[2],
            unique_id=sig[3], description=sig[0], steps=list(run),
        ))
    return groups


def render_sql(p):
    s = p.summary
    header = [
        f"-- dmt plan for {p.project_name} on {p.target_name} ({p.adapter_type})",
        f"-- {s.get('additive', 0)} additive, {s.get('safe', 0)} safe, "
        f"{s.get('destructive', 0)} destructive",
    ]
    blocks = []
    for g in group_steps(p.steps):
        lines = [f"-- {g.label} {g.classification}: {g.description}"]
        lines += [f"{_get(st, 'sql')};" for st in g.steps]
        blocks.append("\n".join(lines))
    body = "\n\n".join(blocks) if blocks else "-- no changes"
    return "\n".join(header) + "\n\n" + body + "\n"
