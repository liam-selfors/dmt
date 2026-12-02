"""Model compiler: turns a project's RawDocuments into one validated Manifest."""

from __future__ import annotations

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlglot
import sqlglot.errors
from sqlglot import exp


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: Optional[str] = None
    line: Optional[int] = None
    node: Optional[str] = None

    def __str__(self):
        return f"{self.path}:{self.line}: {self.severity} {self.code}: {self.message}"


@dataclass
class CompileResult:
    manifest: Any = None
    diagnostics: list = field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _ptr(*parts):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in parts)


def _fv(fc, key):
    v = _g(fc, key)
    if v is None:
        v = _g(fc, "+" + key)
    return v


def _enf(value, folder):
    v = value or "auto"
    if v == "auto" and folder:
        return folder
    return v


_DEFAULT_RE = re.compile(
    r"(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date)",
    re.IGNORECASE,
)
_REF_RE = re.compile(
    r"""\s*ref\(\s*(['"])([^'"]*)\1\s*(?:,\s*(['"])([^'"]*)\3\s*)?\)\s*"""
)
_SRC_RE = re.compile(
    r"""\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*"""
)
_DOMAIN_KEYS = ("type", "nullable", "description", "classification", "tags", "accepted_values")
_IDENTITY_TYPES = ("smallint", "integer", "bigint")


def _parse_ref(text, pkg):
    m = _REF_RE.fullmatch(text)
    if m:
        if m.group(4) is not None:
            return f"entity.{m.group(2)}.{m.group(4)}".lower()
        return f"entity.{pkg}.{m.group(2)}".lower()
    m = _SRC_RE.fullmatch(text)
    if m:
        return f"source.{pkg}.{m.group(2)}.{m.group(4)}".lower()
    return None


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

_DEPS = {
    "manifest_types": "manifest-types",
    "model_file_loader": "model-file-loader",
    "model_schema": "model-schema",
    "project_config": "project-config",
    "type_system": "type-system",
}


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load_dep(modname, slug, repo_root):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    is_pkg = False
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        is_pkg = True
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(modname, None)
        raise
    return mod


def _load_deps(repo_root):
    return {m: _load_dep(m, s, repo_root) for m, s in _DEPS.items()}


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------


class _Rec:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Col:
    __slots__ = ("name", "own", "doc", "ptr", "pkg", "lt", "column", "checks")


class _Compiler:
    def __init__(self, deps, project, target):
        self.mt = deps["manifest_types"]
        self.mfl = deps["model_file_loader"]
        self.ms = deps["model_schema"]
        self.pc = deps["project_config"]
        self.ts = deps["type_system"]
        self.project = project
        self.target = target
        self.diags = []
        self.domains = {}
        self.templates = {}
        self.sources = {}
        self.entities = {}
        self.entity_order = []
        self.source_order = []
        self.built = {}
        self._fc_cache = {}

    # -- diagnostics -------------------------------------------------------

    def err(self, code, message, doc, ptr, node=None):
        ref = _g(doc, "ref")
        self.diags.append(Diagnostic(
            severity="error", code=code, message=message,
            path=_g(ref, "rel_path"), line=self.mfl.line_of(doc, ptr), node=node,
        ))

    # -- driver ------------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = self.ms.validate(_g(doc, "data"))
            for iss in issues:
                self.err("E102", _g(iss, "message"), doc, _g(iss, "pointer"))
            if not issues:
                valid.append(doc)

        for doc in valid:
            self._register(doc)

        for rec in self.source_order:
            self._build_source(rec)
            self.built[rec.uid.lower()] = rec
        enabled = [r for r in self.entity_order if r.enabled]
        for rec in enabled:
            self._build_entity(rec)
            self.built[rec.uid.lower()] = rec

        for rec in enabled:
            self._build_fks(rec)

        self._check_relation_keys(enabled)
        self._check_constraint_names(enabled)

        diags = sorted(
            self.diags,
            key=lambda d: (d.path or "", d.line if d.line is not None else 0, d.code),
        )
        result = CompileResult(manifest=None, diagnostics=diags)
        if not result.ok:
            return result

        nodes = {}
        for rec in enabled + self.source_order:
            nodes[rec.uid] = rec.node
        nodes = dict(sorted(nodes.items()))
        defaults = _g(self.project, "defaults")
        result.manifest = self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=_g(self.project, "name"),
            target_name=_g(self.target, "target_name"),
            adapter_type=_g(self.target, "type"),
            defaults={
                "enforcement": _g(defaults, "enforcement"),
                "strict_constraints": _g(defaults, "strict_constraints"),
            },
            nodes=nodes,
        )
        return result

    # -- registration ------------------------------------------------------

    def _folder(self, pkg, rel_dir):
        key = (pkg, rel_dir)
        if key not in self._fc_cache:
            self._fc_cache[key] = self.pc.folder_config(self.project, pkg, rel_dir)
        return self._fc_cache[key]

    def _register(self, doc):
        data = _g(doc, "data")
        ref = _g(doc, "ref")
        pkg = _g(ref, "package")

        for i, d in enumerate(data.get("domains") or []):
            uid = f"domain.{pkg}.{d['name']}"
            if uid.lower() in self.domains:
                self.err("E201", f"duplicate unique id {uid}", doc, _ptr("domains", i, "name"), uid)
                continue
            self.domains[uid.lower()] = _Rec(doc=doc, idx=i, data=d, pkg=pkg)

        for i, t in enumerate(data.get("templates") or []):
            uid = f"template.{pkg}.{t['name']}"
            if uid.lower() in self.templates:
                self.err("E201", f"duplicate unique id {uid}", doc, _ptr("templates", i, "name"), uid)
                continue
            self.templates[uid.lower()] = _Rec(doc=doc, idx=i, data=t, pkg=pkg)

        for si, src in enumerate(data.get("sources") or []):
            for ti, tbl in enumerate(src.get("tables") or []):
                uid = f"source.{pkg}.{src['name']}.{tbl['name']}"
                base = _ptr("sources", si, "tables", ti)
                if uid.lower() in self.sources:
                    self.err("E201", f"duplicate unique id {uid}", doc, base + "/name", uid)
                    continue
                rec = _Rec(doc=doc, data=tbl, src=src, pkg=pkg, uid=uid, base=base, enf=None,
                           enabled=True)
                self.sources[uid.lower()] = rec
                self.source_order.append(rec)

        for i, e in enumerate(data.get("entities") or []):
            uid = f"entity.{pkg}.{e['name']}"
            base = _ptr("entities", i)
            if uid.lower() in self.entities:
                self.err("E201", f"duplicate unique id {uid}", doc, base + "/name", uid)
                continue
            fc = self._folder(pkg, _g(ref, "rel_dir"))
            if "enabled" in e:
                enabled = e["enabled"]
            else:
                fe = _fv(fc, "enabled")
                enabled = True if fe is None else fe
            rec = _Rec(doc=doc, data=e, pkg=pkg, uid=uid, base=base, fc=fc,
                       enf=_fv(fc, "enforcement"), enabled=enabled)
            self.entities[uid.lower()] = rec
            self.entity_order.append(rec)

    def _lookup(self, reg, kind, ref, pkg):
        if "." in ref:
            p, n = ref.split(".", 1)
        else:
            p, n = pkg, ref
        return reg.get(f"{kind}.{p}.{n}".lower())

    # -- columns -----------------------------------------------------------

    def _make_col(self, raw, doc, ptr, pkg, owner, node):
        ts = self.ts
        name = raw.get("name")
        data = dict(raw)
        type_doc, type_ptr = doc, ptr + "/type"
        checks = []
        if "domain" in raw:
            dom = self._lookup(self.domains, "domain", raw["domain"], pkg)
            if dom is None:
                self.err("E203", f"unknown domain {raw['domain']}", doc, ptr + "/domain", node)
            else:
                for key in _DOMAIN_KEYS:
                    if key not in raw and key in dom.data:
                        data[key] = dom.data[key]
                if "type" not in raw:
                    type_doc, type_ptr = dom.doc, _ptr("domains", dom.idx, "type")
                for n, expr in enumerate(dom.data.get("checks") or [], 1):
                    checks.append((f"ck_{owner}_{name}_{n}", expr.replace("{column}", name)))

        lt = None
        text = data.get("type")
        if text is not None:
            try:
                lt = ts.parse_type(text)
                text = ts.format_type(lt)
            except ts.TypeParseError as e:
                self.err("E205", str(e), type_doc, type_ptr, node)

        default = raw.get("default")
        if default is not None and not _DEFAULT_RE.fullmatch(str(default)):
            self.err("E215", f"invalid default {default} for column {name}", doc, ptr + "/default", node)

        identity = raw.get("identity", False)
        if identity is True and lt is not None and _g(lt, "name") not in _IDENTITY_TYPES:
            self.err("E213", f"identity column {name} must be smallint, integer or bigint, not {text}",
                     doc, ptr + "/identity", node)

        av = data.get("accepted_values")
        c = _Col()
        c.name = name
        c.own = raw
        c.doc = doc
        c.ptr = ptr
        c.pkg = pkg
        c.lt = lt
        c.checks = checks
        c.column = self.mt.Column(
            name=name, type=text, nullable=data.get("nullable", True), default=default,
            identity=identity, description=data.get("description", ""),
            classification=data.get("classification"), tags=list(data.get("tags") or []),
            accepted_values=list(av) if av is not None else None,
            meta=copy.deepcopy(raw.get("meta") or {}), renamed_from=raw.get("renamed_from"),
        )
        return c

    def _set_cols(self, rec, cols):
        seen = set()
        out = []
        for c in cols:
            k = c.name.lower()
            if k in seen:
                self.err("E202", f"duplicate column {c.name}", c.doc, c.ptr + "/name", rec.uid)
                continue
            seen.add(k)
            out.append(c)
        rec.cols = out
        rec.by_lower = {c.name.lower(): c for c in out}

    def _spell(self, rec, names):
        out = []
        for n in names:
            c = rec.by_lower.get(str(n).lower())
            out.append(c.name if c is not None else str(n))
        return out

    def _resolve_cols(self, rec, names, ptr_base, kind, cname):
        out = []
        for j, cn in enumerate(names):
            c = rec.by_lower.get(str(cn).lower())
            if c is None:
                self.err("E211", f"column {cn} of {kind} {cname} does not exist",
                         rec.doc, ptr_base + _ptr(j), rec.uid)
            else:
                out.append(c)
        return out

    # -- keys --------------------------------------------------------------

    def _build_keys(self, rec, owner):
        mt = self.mt
        data, base = rec.data, rec.base
        rec.pk_cons = []
        rec.uk_cons = []
        pk_val = data.get("primary_key")
        flags = [c for c in rec.cols if c.own.get("primary_key") is True]
        kcols = None
        if pk_val:
            if flags:
                self.err("E214", "primary key declared both at entity level and on columns",
                         rec.doc, base + "/primary_key", rec.uid)
            if isinstance(pk_val, dict):
                names = pk_val.get("columns") or []
                pname = pk_val.get("name")
                penf = pk_val.get("enforcement")
                cptr = base + "/primary_key/columns"
            else:
                names = pk_val
                pname = None
                penf = None
                cptr = base + "/primary_key"
            pk_name = pname or f"pk_{owner}"
            kcols = self._resolve_cols(rec, names, cptr, "primary key", pk_name)
            pk_doc, pk_ptr = rec.doc, base + "/primary_key"
        elif flags:
            kcols = flags
            pk_name = f"pk_{owner}"
            penf = None
            pk_doc, pk_ptr = flags[0].doc, flags[0].ptr + "/primary_key"
        rec.pk = None
        if kcols is not None:
            for c in kcols:
                if c.own.get("nullable") is True:
                    self.err("E212", f"primary key column {c.name} cannot be nullable",
                             c.doc, c.ptr + "/nullable", rec.uid)
                c.column.nullable = False
            rec.pk = mt.KeyConstraint(name=pk_name, columns=[c.name for c in kcols],
                                      enforcement=_enf(penf, rec.enf))
            rec.pk_cons.append((pk_name, pk_doc, pk_ptr))

        uks = []
        for j, uk in enumerate(data.get("unique_keys") or []):
            p = base + _ptr("unique_keys", j)
            names = uk.get("columns") or []
            uname = uk.get("name") or "_".join([f"uq_{owner}"] + self._spell(rec, names))
            ucols = self._resolve_cols(rec, names, p + "/columns", "unique key", uname)
            uks.append(mt.KeyConstraint(name=uname, columns=[c.name for c in ucols],
                                        enforcement=_enf(uk.get("enforcement"), rec.enf)))
            rec.uk_cons.append((uname, rec.doc, p))
        for c in rec.cols:
            if c.own.get("unique") is True:
                uname = f"uq_{owner}_{c.name}"
                uks.append(mt.KeyConstraint(name=uname, columns=[c.name],
                                            enforcement=_enf(None, rec.enf)))
                rec.uk_cons.append((uname, c.doc, c.ptr + "/unique"))
        rec.uks = uks

    # -- checks ------------------------------------------------------------

    def _validate_check(self, rec, name, expr, doc, ptr):
        try:
            parsed = sqlglot.parse_one(expr)
        except sqlglot.errors.SqlglotError as e:
            self.err("E216", f"check {name}: cannot parse expression {expr}: {e}", doc, ptr, rec.uid)
            return
        reported = set()
        for col in parsed.find_all(exp.Column):
            k = col.name.lower()
            if k not in rec.by_lower and k not in reported:
                reported.add(k)
                self.err("E211", f"column {col.name} of check {name} does not exist",
                         doc, ptr, rec.uid)

    # -- nodes -------------------------------------------------------------

    def _build_source(self, rec):
        tbl, src = rec.data, rec.src
        owner = tbl["name"]
        cols = [self._make_col(c, rec.doc, rec.base + _ptr("columns", k), rec.pkg, owner, rec.uid)
                for k, c in enumerate(tbl.get("columns") or [])]
        self._set_cols(rec, cols)
        self._build_keys(rec, owner)
        rec.node = self.mt.Node(
            unique_id=rec.uid, resource_type="source", package=rec.pkg, name=owner,
            database=src.get("database"), schema=src.get("schema"), source_name=src["name"],
            description=tbl.get("description", ""),
            columns=[c.column for c in rec.cols], primary_key=rec.pk, unique_keys=rec.uks,
            original_file_path=_g(_g(rec.doc, "ref"), "rel_path"),
        )

    def _build_entity(self, rec):
        mt = self.mt
        data, doc, base, pkg, fc = rec.data, rec.doc, rec.base, rec.pkg, rec.fc
        owner = data["name"]

        cols = [self._make_col(c, doc, base + _ptr("columns", k), pkg, owner, rec.uid)
                for k, c in enumerate(data.get("columns") or [])]
        names = {c.name.lower() for c in cols}
        for j, tref in enumerate(data.get("templates") or []):
            tp = self._lookup(self.templates, "template", tref, pkg)
            if tp is None:
                self.err("E204", f"unknown template {tref}", doc, base + _ptr("templates", j), rec.uid)
                continue
            for k, tc in enumerate(tp.data.get("columns") or []):
                if str(tc.get("name")).lower() in names:
                    self.err("E218", f"column {tc.get('name')} of template {tref} duplicates an existing column",
                             doc, base + _ptr("templates", j), rec.uid)
                    continue
                col = self._make_col(tc, tp.doc, _ptr("templates", tp.idx, "columns", k),
                                     tp.pkg, owner, rec.uid)
                names.add(col.name.lower())
                cols.append(col)
        self._set_cols(rec, cols)
        self._build_keys(rec, owner)

        checks = []
        rec.ck_cons = []
        n = 0
        for j, ck in enumerate(data.get("checks") or []):
            p = base + _ptr("checks", j)
            cname = ck.get("name")
            if not cname:
                n += 1
                cname = f"ck_{owner}_{n}"
            expr = ck.get("expression")
            self._validate_check(rec, cname, expr, doc, p + "/expression")
            checks.append(mt.Check(name=cname, expression=expr,
                                   enforcement=_enf(ck.get("enforcement"), rec.enf)))
            rec.ck_cons.append((cname, doc, p))
        for c in rec.cols:
            for cname, expr in c.checks:
                p = c.ptr + "/domain"
                self._validate_check(rec, cname, expr, c.doc, p)
                checks.append(mt.Check(name=cname, expression=expr, enforcement=_enf(None, rec.enf)))
                rec.ck_cons.append((cname, c.doc, p))

        indexes = []
        rec.ix_cons = []
        for j, ix in enumerate(data.get("indexes") or []):
            p = base + _ptr("indexes", j)
            inames = ix.get("columns") or []
            iname = ix.get("name") or "_".join([f"ix_{owner}"] + self._spell(rec, inames))
            icols = self._resolve_cols(rec, inames, p + "/columns", "index", iname)
            indexes.append(mt.Index(name=iname, columns=[c.name for c in icols],
                                    unique=ix.get("unique", False)))
            rec.ix_cons.append((iname, doc, p))

        tags = []
        for t in list(_fv(fc, "tags") or []) + list(data.get("tags") or []):
            if t not in tags:
                tags.append(t)
        meta = copy.deepcopy(_fv(fc, "meta") or {})
        meta.update(copy.deepcopy(data.get("meta") or {}))
        defaults = _g(self.project, "defaults")
        schema = (data.get("schema") or _fv(fc, "schema") or _g(defaults, "schema")
                  or _g(self.target, "schema"))
        subject_area = data["subject_area"] if "subject_area" in data else _fv(fc, "subject_area")
        owner_v = data["owner"] if "owner" in data else _fv(fc, "owner")

        rec.node = mt.Node(
            unique_id=rec.uid, resource_type="entity", package=pkg, name=owner,
            database=None, schema=schema, source_name=None,
            description=data.get("description", ""), subject_area=subject_area, tags=tags,
            owner=owner_v, meta=meta, columns=[c.column for c in rec.cols],
            primary_key=rec.pk, unique_keys=rec.uks, foreign_keys=[], checks=checks,
            indexes=indexes, physical=copy.deepcopy(data.get("physical") or {}),
            grants=[mt.Grant(privilege=g.get("privilege"), to=list(g.get("to") or []))
                    for g in data.get("grants") or []],
            renamed_from=data.get("renamed_from"),
            original_file_path=_g(_g(doc, "ref"), "rel_path"),
        )

    # -- foreign keys ------------------------------------------------------

    def _target(self, text, pkg, doc, ptr, node):
        uid = _parse_ref(text, pkg)
        if uid is not None:
            ent = self.entities.get(uid)
            if ent is not None and not ent.enabled:
                self.err("E207", f"reference {text} names disabled entity {ent.uid}", doc, ptr, node)
                return None
            tgt = self.built.get(uid)
            if tgt is not None:
                return tgt
        self.err("E206", f"unresolved reference {text}", doc, ptr, node)
        return None

    def _fk_name(self, owner, tgt, counts):
        key = tgt.uid.lower()
        counts[key] = counts.get(key, 0) + 1
        base = f"fk_{owner}_{tgt.node.name}"
        return base if counts[key] == 1 else f"{base}_{counts[key]}"

    def _compat(self, rec, name, c, pc, tgt, doc, ptr):
        if c.lt is not None and pc.lt is not None and not self.ts.fk_compatible(c.lt, pc.lt):
            self.err("E210",
                     f"foreign key {name}: column {c.name} ({c.column.type}) is not compatible with "
                     f"{tgt.uid}.{pc.name} ({pc.column.type})", doc, ptr, rec.uid)

    def _make_fk(self, rec, name, spec, kcols, tgt, rcols):
        child = [c.name for c in kcols]
        card = spec.get("cardinality")
        if card is None:
            s = {c.lower() for c in child}
            keys = ([rec.pk] if rec.pk is not None else []) + rec.uks
            card = ("one_to_one" if any(s == {x.lower() for x in k.columns} for k in keys)
                    else "many_to_one")
        opt = spec.get("optional")
        if opt is None:
            opt = any(c.column.nullable for c in kcols)
        return self.mt.ForeignKey(
            name=name, columns=child, ref_unique_id=tgt.uid, referenced_columns=rcols,
            on_delete=spec.get("on_delete", "no_action"), on_update=spec.get("on_update", "no_action"),
            cardinality=card, optional=opt, enforcement=_enf(spec.get("enforcement"), rec.enf),
        )

    def _build_fks(self, rec):
        data, base, doc = rec.data, rec.base, rec.doc
        owner = data["name"]
        counts = {}
        fks = []
        rec.fk_cons = []
        for j, fk in enumerate(data.get("foreign_keys") or []):
            p = base + _ptr("foreign_keys", j)
            ref_text = fk.get("references")
            tgt = self._target(ref_text, rec.pkg, doc, p + "/references", rec.uid)
            if tgt is None:
                continue
            default_name = self._fk_name(owner, tgt, counts)
            name = fk.get("name") or default_name
            names = fk.get("columns") or []
            kcols = self._resolve_cols(rec, names, p + "/columns", "foreign key", name)
            rc_given = fk.get("referenced_columns")
            rc_ptr = p + "/referenced_columns" if rc_given is not None else p
            pcols = None
            check_count = True
            if not tgt.cols:
                if rc_given is None:
                    self.err("E208", f"foreign key {name}: referenced_columns must be given for "
                                     f"{tgt.uid}, which declares no columns", doc, rc_ptr, rec.uid)
                    check_count = False
                    rcols = []
                else:
                    rcols = list(rc_given)
            else:
                pk = tgt.pk
                rc = rc_given if rc_given is not None else (list(pk.columns) if pk is not None else [])
                rl = [str(x).lower() for x in rc]
                match = None
                for key in ([pk] if pk is not None else []) + tgt.uks:
                    if [x.lower() for x in key.columns] == rl:
                        match = key
                        break
                if match is None:
                    self.err("E208", f"foreign key {name}: referenced columns {', '.join(map(str, rc))} "
                                     f"are not the primary key or a unique key of {tgt.uid}",
                             doc, rc_ptr, rec.uid)
                    rcols = [str(x) for x in rc]
                else:
                    rcols = list(match.columns)
                    pcols = [tgt.by_lower[x.lower()] for x in rcols]
            if check_count and len(names) != len(rcols):
                self.err("E209", f"foreign key {name}: {len(names)} columns but {len(rcols)} "
                                 f"referenced columns", doc, p, rec.uid)
            elif pcols is not None and len(kcols) == len(names):
                for c, pc in zip(kcols, pcols):
                    self._compat(rec, name, c, pc, tgt, doc, p)
            fks.append(self._make_fk(rec, name, fk, kcols, tgt, rcols))
            rec.fk_cons.append((name, doc, p))

        for c in rec.cols:
            ref_text = c.own.get("references")
            if ref_text is None:
                continue
            p = c.ptr + "/references"
            tgt = self._target(ref_text, c.pkg, c.doc, p, rec.uid)
            if tgt is None:
                continue
            pk = tgt.pk
            if pk is None or len(pk.columns) != 1:
                self.err("E219", f"column {c.name} references {ref_text}, whose primary key is not "
                                 f"exactly one column", c.doc, p, rec.uid)
                continue
            name = self._fk_name(owner, tgt, counts)
            pc = tgt.by_lower[pk.columns[0].lower()]
            self._compat(rec, name, c, pc, tgt, c.doc, p)
            fks.append(self._make_fk(rec, name, {}, [c], tgt, list(pk.columns)))
            rec.fk_cons.append((name, c.doc, p))
        rec.node.foreign_keys = fks

    # -- cross-entity checks ----------------------------------------------

    def _check_relation_keys(self, enabled):
        seen = {}
        for rec in enabled:
            rk = self.mt.relation_key(rec.node)
            if rk in seen:
                self.err("E201", f"relation {rk} of {rec.uid} is already declared by {seen[rk]}",
                         rec.doc, rec.base + "/name", rec.uid)
            else:
                seen[rk] = rec.uid

    def _check_constraint_names(self, enabled):
        by_schema = {}
        for rec in enabled:
            schema = rec.node.schema
            used = by_schema.setdefault(str(schema).lower(), set())
            for name, doc, ptr in rec.pk_cons + rec.uk_cons + rec.fk_cons + rec.ck_cons + rec.ix_cons:
                k = str(name).lower()
                if k in used:
                    self.err("E217", f"constraint name {name} is already used in schema {schema}",
                             doc, ptr, rec.uid)
                else:
                    used.add(k)


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


def compile_documents(docs, project, target, *, repo_root=None):
    deps = _load_deps(repo_root)
    return _Compiler(deps, project, target).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    deps = _load_deps(repo_root)
    mfl = deps["model_file_loader"]
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as e:
        return CompileResult(manifest=None, diagnostics=[Diagnostic(
            severity="error", code="E101", message=_g(e, "message"),
            path=_g(e, "path"), line=_g(e, "line"), node=None,
        )])
    return _Compiler(deps, project, target).run(list(docs))
