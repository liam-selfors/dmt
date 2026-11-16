"""Model compiler: turns a project's model files into one validated Manifest."""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from types import SimpleNamespace

import sqlglot
from sqlglot import exp as _exp
from sqlglot.errors import ParseError, TokenError


# ---------------------------------------------------------------------------
# Public data types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: object = None
    line: object = None
    node: object = None

    def __str__(self):
        return f"{self.path}:{self.line}: {self.severity} {self.code}: {self.message}"


@dataclass
class CompileResult:
    manifest: object = None
    diagnostics: list = field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

_DEPS = (
    ("mfl", "model_file_loader", "model-file-loader"),
    ("ms", "model_schema", "model-schema"),
    ("ts", "type_system", "type-system"),
    ("mt", "manifest_types", "manifest-types"),
    ("pc", "project_config", "project-config"),
)

_LOADED = {}


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_dep(module_name, slug, repo_root):
    rel = os.path.join("gen", slug)
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    else:
        base = os.path.join(_tool_root(), rel)
    pkg_dir = os.path.join(base, module_name)
    pkg_init = os.path.join(pkg_dir, "__init__.py")
    if os.path.isfile(pkg_init):
        path = os.path.abspath(pkg_init)
        search = [os.path.abspath(pkg_dir)]
    else:
        path = os.path.abspath(os.path.join(base, module_name + ".py"))
        search = None
    mod = _LOADED.get(path)
    if mod is not None:
        return mod
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    _LOADED[path] = mod
    spec.loader.exec_module(mod)
    return mod


def _deps(repo_root):
    return SimpleNamespace(
        **{key: _load_dep(name, slug, repo_root) for key, name, slug in _DEPS}
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _first(*values):
    for v in values:
        if v is not None:
            return v
    return None


def _fcv(fc, key):
    v = _get(fc, key)
    if v is not None:
        return v
    return _get(fc, "+" + key)


def _enf(value, folder):
    if value is None or value == "auto":
        return _first(folder, "auto")
    return value


_DEFAULT_RE = re.compile(
    r"(?i)-?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date"
)
_INT_TYPES = ("smallint", "integer", "bigint")
_REF1 = re.compile(r"""\s*ref\(\s*(['"])([^'"]*)\1\s*\)\s*""")
_REF2 = re.compile(
    r"""\s*ref\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*"""
)
_SRC = re.compile(
    r"""\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*"""
)
_MERGE_KEYS = ("type", "nullable", "description", "classification", "tags", "accepted_values")


class _Col:
    pass


class _Rec:
    def __init__(self, **kw):
        self.__dict__.update(kw)


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------


class _Compiler:
    def __init__(self, deps, project, target):
        self.mfl = deps.mfl
        self.ms = deps.ms
        self.ts = deps.ts
        self.mt = deps.mt
        self.pc = deps.pc
        self.project = project
        self.target = target
        self.diags = []
        self.tcache = {}
        self.fccache = {}
        self.domains = {}
        self.templates = {}
        self.entities = []
        self.ent_index = {}
        self.sources = []
        self.src_index = {}

    # -- utilities ---------------------------------------------------------

    def diag(self, code, message, doc, pointer, node):
        ref = _get(doc, "ref")
        self.diags.append(
            Diagnostic(
                "error",
                code,
                message,
                _get(ref, "rel_path"),
                self.mfl.line_of(doc, pointer),
                node,
            )
        )

    def _pkg(self, doc):
        return _get(_get(doc, "ref"), "package")

    def _folder(self, doc):
        ref = _get(doc, "ref")
        key = (_get(ref, "package"), _get(ref, "rel_dir"))
        hit = self.fccache.get(key)
        if hit is None:
            hit = self.pc.folder_config(self.project, key[0], key[1])
            self.fccache[key] = hit
        return hit

    def _parse(self, text):
        hit = self.tcache.get(text)
        if hit is None:
            try:
                lt = self.ts.parse_type(text)
                hit = (lt, self.ts.format_type(lt), None)
            except self.ts.TypeParseError as ex:
                hit = (None, text, str(ex))
            self.tcache[text] = hit
        return hit

    def _resolve_named(self, table, name, pkg):
        if "." in name:
            pkg, name = name.split(".", 1)
        return table.get((pkg.lower(), name.lower()))

    def _resolve_ref(self, text, pkg):
        s = str(text)
        m = _REF1.fullmatch(s)
        if m:
            return self.ent_index.get(f"entity.{pkg}.{m.group(2)}".lower())
        m = _REF2.fullmatch(s)
        if m:
            return self.ent_index.get(f"entity.{m.group(2)}.{m.group(4)}".lower())
        m = _SRC.fullmatch(s)
        if m:
            return self.src_index.get(f"source.{pkg}.{m.group(2)}.{m.group(4)}".lower())
        return None

    # -- pipeline ----------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = list(self.ms.validate(_get(doc, "data")))
            for issue in issues:
                self.diag("E102", _get(issue, "message"), doc, _get(issue, "pointer"), None)
            if not issues:
                valid.append(doc)
        for doc in valid:
            self._declare(doc)
        enabled = [r for r in self.entities if r.enabled]
        for rec in enabled:
            self._build_entity(rec)
        for rec in self.sources:
            self._build_source(rec)
        for rec in enabled:
            self._build_fks(rec)
        self._check_relations(enabled)
        self._check_names(enabled)

        diags = sorted(
            self.diags,
            key=lambda d: (d.path is None, d.path or "", d.line is None, d.line or 0, d.code),
        )
        result = CompileResult(None, diags)
        if result.ok:
            nodes = {}
            for rec in enabled:
                nodes[rec.uid] = rec.node_obj
            for rec in self.sources:
                nodes[rec.uid] = self.mt.Node(**rec.kw)
            defaults = _get(self.project, "defaults")
            result.manifest = self.mt.Manifest(
                metadata=self.mt.new_metadata(),
                project_name=_get(self.project, "name"),
                target_name=_get(self.target, "target_name"),
                adapter_type=_get(self.target, "type"),
                defaults={
                    "enforcement": _get(defaults, "enforcement"),
                    "strict_constraints": _get(defaults, "strict_constraints"),
                },
                nodes=nodes,
            )
        return result

    # -- declarations ------------------------------------------------------

    def _declare_named(self, table, kind, doc, pkg, k, item, base):
        name = _get(item, "name")
        key = (pkg.lower(), name.lower())
        if key in table:
            self.diag("E201", f"duplicate {kind} '{pkg}.{name}'", doc, base + "/name", None)
            return
        table[key] = (doc, k, item)

    def _declare(self, doc):
        pkg = self._pkg(doc)
        data = _get(doc, "data")
        for k, d in enumerate(_get(data, "domains") or []):
            self._declare_named(self.domains, "domain", doc, pkg, k, d, f"/domains/{k}")
        for k, t in enumerate(_get(data, "templates") or []):
            self._declare_named(self.templates, "template", doc, pkg, k, t, f"/templates/{k}")
        for i, e in enumerate(_get(data, "entities") or []):
            name = _get(e, "name")
            uid = f"entity.{pkg}.{name}"
            base = f"/entities/{i}"
            if uid.lower() in self.ent_index:
                self.diag("E201", f"duplicate entity '{uid}'", doc, base + "/name", uid)
                continue
            fc = self._folder(doc)
            rec = _Rec(
                kind="entity",
                doc=doc,
                base=base,
                uid=uid,
                pkg=pkg,
                name=name,
                raw=e,
                fc=fc,
                enabled=_first(_get(e, "enabled"), _fcv(fc, "enabled"), True),
            )
            self.entities.append(rec)
            self.ent_index[uid.lower()] = rec
        for s_i, s in enumerate(_get(data, "sources") or []):
            sname = _get(s, "name")
            for t_i, t in enumerate(_get(s, "tables") or []):
                tname = _get(t, "name")
                uid = f"source.{pkg}.{sname}.{tname}"
                base = f"/sources/{s_i}/tables/{t_i}"
                if uid.lower() in self.src_index:
                    self.diag("E201", f"duplicate source table '{uid}'", doc, base + "/name", uid)
                    continue
                rec = _Rec(
                    kind="source",
                    doc=doc,
                    base=base,
                    uid=uid,
                    pkg=pkg,
                    name=tname,
                    raw=t,
                    source=s,
                    enabled=True,
                )
                self.sources.append(rec)
                self.src_index[uid.lower()] = rec

    # -- columns -----------------------------------------------------------

    def _column(self, c, doc, ptr, pkg, uid, owner):
        col = _Col()
        col.name = _get(c, "name")
        col.raw = c
        col.doc = doc
        col.ptr = ptr
        col.pkg = pkg
        col.pk = False
        col.checks = []
        merged = {k: _get(c, k) for k in _MERGE_KEYS}
        tdoc, tptr = doc, ptr + "/type"
        dname = _get(c, "domain")
        if dname is not None:
            hit = self._resolve_named(self.domains, dname, pkg)
            if hit is None:
                self.diag("E203", f"unknown domain '{dname}'", doc, ptr + "/domain", uid)
            else:
                ddoc, dk, d = hit
                tdoc, tptr = ddoc, f"/domains/{dk}/type"
                for key in _MERGE_KEYS:
                    if merged[key] is None:
                        merged[key] = _get(d, key)
                for n, expr in enumerate(_get(d, "checks") or [], 1):
                    col.checks.append(
                        (
                            f"ck_{owner}_{col.name}_{n}",
                            expr.replace("{column}", col.name),
                            doc,
                            ptr + "/domain",
                        )
                    )
        col.merged = merged
        col.lt = None
        col.fmt = merged["type"]
        if merged["type"] is not None:
            lt, fmt, err = self._parse(merged["type"])
            if err is not None:
                self.diag("E205", err, tdoc, tptr, uid)
            col.lt = lt
            col.fmt = fmt
        dv = _get(c, "default")
        if dv is not None and not _DEFAULT_RE.fullmatch(str(dv)):
            self.diag(
                "E215",
                f"invalid default {dv!r} for column '{col.name}'",
                doc,
                ptr + "/default",
                uid,
            )
        if (
            _get(c, "identity") is True
            and col.lt is not None
            and _get(col.lt, "name") not in _INT_TYPES
        ):
            self.diag(
                "E213",
                f"identity column '{col.name}' must be smallint, integer or bigint, not {col.fmt}",
                doc,
                ptr + "/identity",
                uid,
            )
        return col

    def _own_columns(self, rec, raw_cols, ptr_base):
        cols = []
        seen = {}
        for j, c in enumerate(raw_cols):
            col = self._column(c, rec.doc, f"{ptr_base}/{j}", rec.pkg, rec.uid, rec.name)
            low = col.name.lower()
            if low in seen:
                self.diag(
                    "E202",
                    f"duplicate column '{col.name}' in '{rec.name}'",
                    rec.doc,
                    col.ptr + "/name",
                    rec.uid,
                )
                continue
            seen[low] = col
            cols.append(col)
        return cols, seen

    def _column_obj(self, col):
        m = col.merged
        col.nullable = False if col.pk else _first(m["nullable"], True)
        av = m["accepted_values"]
        return self.mt.Column(
            name=col.name,
            type=col.fmt,
            nullable=col.nullable,
            default=_get(col.raw, "default"),
            identity=bool(_get(col.raw, "identity")),
            description=_first(m["description"], ""),
            classification=m["classification"],
            tags=list(m["tags"] or []),
            accepted_values=None if av is None else list(av),
            meta=dict(_get(col.raw, "meta") or {}),
            renamed_from=_get(col.raw, "renamed_from"),
        )

    def _cols(self, rec, names, doc, ptr, label):
        if rec.colmap is None:
            return list(names)
        out = []
        for n in names:
            col = rec.colmap.get(n.lower())
            if col is None:
                self.diag(
                    "E211",
                    f"column '{n}' in {label} does not exist on '{rec.name}'",
                    doc,
                    ptr,
                    rec.uid,
                )
                out.append(n)
            else:
                out.append(col.name)
        return out

    # -- keys --------------------------------------------------------------

    def _keys(self, rec, spec, enf_f):
        owner = rec.name
        doc = rec.doc
        base = rec.base
        rec.cons_keys = []
        pkv = _get(spec, "primary_key")
        if isinstance(pkv, list):
            raw_pk, pk_name, pk_enf = pkv, None, None
        else:
            raw_pk = _get(pkv, "columns") or []
            pk_name = _get(pkv, "name")
            pk_enf = _get(pkv, "enforcement")
        flagged = [c for c in rec.cols if _get(c.raw, "primary_key") is True]
        if raw_pk and flagged:
            self.diag(
                "E214",
                f"'{owner}' declares its primary key both at entity and column level",
                doc,
                base + "/primary_key",
                rec.uid,
            )
        if raw_pk:
            names = self._cols(
                rec, raw_pk, doc, base + "/primary_key", _first(pk_name, "primary key")
            )
        else:
            names = [c.name for c in flagged]
        rec.pk = None
        rec.pk_cols = names
        if names:
            pname = _first(pk_name, f"pk_{owner}")
            rec.pk = self.mt.KeyConstraint(
                name=pname, columns=list(names), enforcement=_enf(pk_enf, enf_f)
            )
            src = (
                (doc, base + "/primary_key")
                if raw_pk
                else (flagged[0].doc, flagged[0].ptr + "/primary_key")
            )
            rec.cons_keys.append((pname, src[0], src[1]))
        lows = {n.lower() for n in names}
        for c in rec.cols:
            if c.name.lower() in lows:
                c.pk = True
                if _get(c.raw, "nullable") is True:
                    self.diag(
                        "E212",
                        f"primary key column '{c.name}' of '{owner}' is declared nullable",
                        c.doc,
                        c.ptr + "/nullable",
                        rec.uid,
                    )
        rec.uks = []
        rec.uk_cols = []
        for u, uk in enumerate(_get(spec, "unique_keys") or []):
            ptr = f"{base}/unique_keys/{u}"
            given = _get(uk, "name")
            ucols = self._cols(
                rec, _get(uk, "columns") or [], doc, ptr + "/columns", _first(given, "unique key")
            )
            uname = _first(given, f"uq_{owner}_" + "_".join(ucols))
            rec.uks.append(
                self.mt.KeyConstraint(
                    name=uname,
                    columns=list(ucols),
                    enforcement=_enf(_get(uk, "enforcement"), enf_f),
                )
            )
            rec.uk_cols.append(ucols)
            rec.cons_keys.append((uname, doc, ptr))
        for c in rec.cols:
            if _get(c.raw, "unique") is True:
                uname = f"uq_{owner}_{c.name}"
                rec.uks.append(
                    self.mt.KeyConstraint(
                        name=uname, columns=[c.name], enforcement=_enf(None, enf_f)
                    )
                )
                rec.uk_cols.append([c.name])
                rec.cons_keys.append((uname, c.doc, c.ptr + "/unique"))

    # -- checks ------------------------------------------------------------

    def _check_expr(self, expr, rec, doc, ptr, cname):
        try:
            tree = sqlglot.parse_one(expr)
        except (ParseError, TokenError) as ex:
            self.diag(
                "E216",
                f"check '{cname}': cannot parse expression {expr!r}: {ex}",
                doc,
                ptr,
                rec.uid,
            )
            return
        for c in tree.find_all(_exp.Column):
            if c.name.lower() not in rec.colmap:
                self.diag(
                    "E211",
                    f"column '{c.name}' in check '{cname}' does not exist on '{rec.name}'",
                    doc,
                    ptr,
                    rec.uid,
                )

    # -- entities ----------------------------------------------------------

    def _build_entity(self, rec):
        e = rec.raw
        doc = rec.doc
        base = rec.base
        name = rec.name
        fc = rec.fc
        cols, seen = self._own_columns(rec, _get(e, "columns") or [], base + "/columns")
        for k, tname in enumerate(_get(e, "templates") or []):
            hit = self._resolve_named(self.templates, tname, rec.pkg)
            if hit is None:
                self.diag(
                    "E204", f"unknown template '{tname}'", doc, f"{base}/templates/{k}", rec.uid
                )
                continue
            tdoc, tk, tmpl = hit
            tpkg = self._pkg(tdoc)
            for j, c in enumerate(_get(tmpl, "columns") or []):
                col = self._column(c, tdoc, f"/templates/{tk}/columns/{j}", tpkg, rec.uid, name)
                low = col.name.lower()
                if low in seen:
                    self.diag(
                        "E218",
                        f"template '{tname}' column '{col.name}' conflicts with an existing column of '{name}'",
                        doc,
                        f"{base}/templates/{k}",
                        rec.uid,
                    )
                    continue
                seen[low] = col
                cols.append(col)
        rec.cols = cols
        rec.colmap = seen
        enf_f = _fcv(fc, "enforcement")
        self._keys(rec, e, enf_f)

        checks = []
        rec.cons_checks = []
        unnamed = 0
        for k, ck in enumerate(_get(e, "checks") or []):
            ptr = f"{base}/checks/{k}"
            cname = _get(ck, "name")
            if cname is None:
                unnamed += 1
                cname = f"ck_{name}_{unnamed}"
            expr = _get(ck, "expression")
            self._check_expr(expr, rec, doc, ptr + "/expression", cname)
            checks.append(
                self.mt.Check(
                    name=cname, expression=expr, enforcement=_enf(_get(ck, "enforcement"), enf_f)
                )
            )
            rec.cons_checks.append((cname, doc, ptr))
        for col in cols:
            for cname, expr, cdoc, cptr in col.checks:
                self._check_expr(expr, rec, cdoc, cptr, cname)
                checks.append(
                    self.mt.Check(name=cname, expression=expr, enforcement=_enf(None, enf_f))
                )
                rec.cons_checks.append((cname, cdoc, cptr))

        indexes = []
        rec.cons_ix = []
        for x, ix in enumerate(_get(e, "indexes") or []):
            ptr = f"{base}/indexes/{x}"
            given = _get(ix, "name")
            icols = self._cols(
                rec, _get(ix, "columns") or [], doc, ptr + "/columns", _first(given, "index")
            )
            iname = _first(given, f"ix_{name}_" + "_".join(icols))
            indexes.append(
                self.mt.Index(name=iname, columns=list(icols), unique=bool(_get(ix, "unique")))
            )
            rec.cons_ix.append((iname, doc, ptr))

        defaults = _get(self.project, "defaults")
        rec.schema = _first(
            _get(e, "schema"),
            _fcv(fc, "schema"),
            _get(defaults, "schema"),
            _get(self.target, "schema"),
        )
        tags = []
        for t in list(_fcv(fc, "tags") or []) + list(_get(e, "tags") or []):
            if t not in tags:
                tags.append(t)
        meta = dict(_fcv(fc, "meta") or {})
        meta.update(_get(e, "meta") or {})
        grants = [
            self.mt.Grant(privilege=_get(g, "privilege"), to=list(_get(g, "to") or []))
            for g in (_get(e, "grants") or [])
        ]
        rec.kw = dict(
            unique_id=rec.uid,
            resource_type="entity",
            package=rec.pkg,
            name=name,
            database=None,
            schema=rec.schema,
            source_name=None,
            description=_first(_get(e, "description"), ""),
            subject_area=_first(_get(e, "subject_area"), _fcv(fc, "subject_area")),
            tags=tags,
            owner=_first(_get(e, "owner"), _fcv(fc, "owner")),
            meta=meta,
            columns=[self._column_obj(c) for c in cols],
            primary_key=rec.pk,
            unique_keys=rec.uks,
            foreign_keys=[],
            checks=checks,
            indexes=indexes,
            physical=dict(_get(e, "physical") or {}),
            grants=grants,
            renamed_from=_get(e, "renamed_from"),
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )

    # -- sources -----------------------------------------------------------

    def _build_source(self, rec):
        t = rec.raw
        s = rec.source
        cols, seen = self._own_columns(rec, _get(t, "columns") or [], rec.base + "/columns")
        rec.cols = cols
        rec.colmap = seen if cols else None
        self._keys(rec, t, None)
        rec.kw = dict(
            unique_id=rec.uid,
            resource_type="source",
            package=rec.pkg,
            name=rec.name,
            database=_get(s, "database"),
            schema=_get(s, "schema"),
            source_name=_get(s, "name"),
            description=_first(_get(t, "description"), ""),
            columns=[self._column_obj(c) for c in cols],
            primary_key=rec.pk,
            unique_keys=rec.uks,
            original_file_path=_get(_get(rec.doc, "ref"), "rel_path"),
        )

    # -- foreign keys ------------------------------------------------------

    def _build_fks(self, rec):
        e = rec.raw
        doc = rec.doc
        base = rec.base
        enf_f = _fcv(rec.fc, "enforcement")
        specs = []
        for f, fk in enumerate(_get(e, "foreign_keys") or []):
            ptr = f"{base}/foreign_keys/{f}"
            specs.append(
                (
                    fk,
                    _get(fk, "columns") or [],
                    _get(fk, "references"),
                    doc,
                    ptr,
                    ptr + "/references",
                    rec.pkg,
                    _get(fk, "referenced_columns"),
                    False,
                )
            )
        for col in rec.cols:
            ref = _get(col.raw, "references")
            if ref is not None:
                specs.append(
                    (None, [col.name], ref, col.doc, col.ptr, col.ptr + "/references",
                     col.pkg, None, True)
                )
        counts = {}
        fkobjs = []
        rec.cons_fks = []
        for fk, raw_cols, ref, fdoc, ptr, rptr, pkg, given, single in specs:
            given_name = _get(fk, "name")
            child = self._cols(
                rec, raw_cols, fdoc, ptr + "/columns", _first(given_name, "foreign key")
            )
            tgt = self._resolve_ref(ref, pkg)
            if tgt is None:
                self.diag("E206", f"unresolved reference {ref}", fdoc, rptr, rec.uid)
                continue
            if not tgt.enabled:
                self.diag(
                    "E207",
                    f"reference {ref} names disabled entity '{tgt.uid}'",
                    fdoc,
                    rptr,
                    rec.uid,
                )
                continue
            key = tgt.uid.lower()
            n = counts.get(key, 0) + 1
            counts[key] = n
            name = _first(
                given_name, f"fk_{rec.name}_{tgt.name}" + (f"_{n}" if n > 1 else "")
            )
            if single and len(tgt.pk_cols) != 1:
                self.diag(
                    "E219",
                    f"foreign key '{name}': {ref} does not have a single-column primary key",
                    fdoc,
                    rptr,
                    rec.uid,
                )
                continue
            if tgt.colmap is None and given is None:
                self.diag(
                    "E208",
                    f"foreign key '{name}': referenced_columns must be given for source table '{tgt.uid}' without declared columns",
                    fdoc,
                    ptr,
                    rec.uid,
                )
                continue
            refcols = list(given) if given is not None else list(tgt.pk_cols)
            if tgt.colmap is not None:
                low = [x.lower() for x in refcols]
                keys = ([tgt.pk_cols] if tgt.pk_cols else []) + tgt.uk_cols
                match = None
                for k in keys:
                    if [x.lower() for x in k] == low:
                        match = k
                        break
                if match is None:
                    self.diag(
                        "E208",
                        f"foreign key '{name}': referenced columns {refcols} are not the primary key or a unique key of '{tgt.uid}'",
                        fdoc,
                        ptr,
                        rec.uid,
                    )
                else:
                    refcols = list(match)
            if len(refcols) != len(child):
                self.diag(
                    "E209",
                    f"foreign key '{name}' has {len(child)} columns but {len(refcols)} referenced columns",
                    fdoc,
                    ptr,
                    rec.uid,
                )
            if tgt.colmap is not None:
                for cc, pc in zip(child, refcols):
                    ccol = rec.colmap.get(cc.lower())
                    pcol = tgt.colmap.get(pc.lower())
                    if (
                        ccol is not None
                        and pcol is not None
                        and ccol.lt is not None
                        and pcol.lt is not None
                        and not self.ts.fk_compatible(ccol.lt, pcol.lt)
                    ):
                        self.diag(
                            "E210",
                            f"foreign key '{name}': column '{rec.name}.{cc}' ({ccol.fmt}) is not compatible with '{tgt.name}.{pc}' ({pcol.fmt})",
                            fdoc,
                            ptr,
                            rec.uid,
                        )
            lows = {x.lower() for x in child}
            one = any(lows == {x.lower() for x in k} for k in [rec.pk_cols] + rec.uk_cols)
            optional = any(
                rec.colmap[x.lower()].nullable for x in child if x.lower() in rec.colmap
            )
            fkobjs.append(
                self.mt.ForeignKey(
                    name=name,
                    columns=list(child),
                    ref_unique_id=tgt.uid,
                    referenced_columns=list(refcols),
                    on_delete=_first(_get(fk, "on_delete"), "no_action"),
                    on_update=_first(_get(fk, "on_update"), "no_action"),
                    cardinality=_first(
                        _get(fk, "cardinality"), "one_to_one" if one else "many_to_one"
                    ),
                    optional=_first(_get(fk, "optional"), optional),
                    enforcement=_enf(_get(fk, "enforcement"), enf_f),
                )
            )
            rec.cons_fks.append((name, fdoc, ptr))
        rec.kw["foreign_keys"] = fkobjs

    # -- cross-entity checks -----------------------------------------------

    def _check_relations(self, enabled):
        seen = {}
        for rec in enabled:
            rec.node_obj = self.mt.Node(**rec.kw)
            rk = str(self.mt.relation_key(rec.node_obj)).lower()
            if rk in seen:
                self.diag(
                    "E201",
                    f"entity '{rec.uid}' has the same relation as '{seen[rk]}'",
                    rec.doc,
                    rec.base + "/name",
                    rec.uid,
                )
            else:
                seen[rk] = rec.uid

    def _check_names(self, enabled):
        seen = {}
        for rec in enabled:
            sch = str(rec.schema).lower()
            for cname, cdoc, cptr in rec.cons_keys + rec.cons_fks + rec.cons_checks + rec.cons_ix:
                key = (sch, cname.lower())
                if key in seen:
                    self.diag(
                        "E217",
                        f"constraint name '{cname}' is already used in schema '{rec.schema}' by '{seen[key]}'",
                        cdoc,
                        cptr,
                        rec.uid,
                    )
                else:
                    seen[key] = rec.uid


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compile_documents(docs, project, target, *, repo_root=None):
    deps = _deps(repo_root)
    return _Compiler(deps, project, target).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    deps = _deps(repo_root)
    mfl = deps.mfl
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as ex:
        d = Diagnostic(
            "error", "E101", _get(ex, "message"), _get(ex, "path"), _get(ex, "line"), None
        )
        return CompileResult(None, [d])
    return compile_documents(docs, project, target, repo_root=repo_root)
