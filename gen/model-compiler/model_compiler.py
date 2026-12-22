"""Model compiler: turns a project's RawDocuments into one validated Manifest."""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlglot
import sqlglot.errors
from sqlglot import exp as _exp


# ---------------------------------------------------------------------------
# helpers


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _dep(slug, modname, repo_root):
    base = None
    if repo_root is not None:
        base = os.path.join(str(repo_root), "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    if os.path.isfile(flat):
        path, search = flat, None
    else:
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(modname)
    if existing is not None:
        ef = getattr(existing, "__file__", None)
        if ef and os.path.realpath(ef) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _fcv(fc, key):
    v = _g(fc, "+" + key)
    if v is None:
        v = _g(fc, key)
    return v


_INT_TYPES = ("smallint", "integer", "bigint")
_DOMAIN_KEYS = ("type", "nullable", "description", "classification", "tags",
                "accepted_values")
_DEFAULT_RE = re.compile(
    r"^(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null"
    r"|current_timestamp|current_date)$",
    re.IGNORECASE)
_REF1 = re.compile(r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*\)\s*$""")
_REF2 = re.compile(
    r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*$""")
_SRC = re.compile(
    r"""^\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*$""")


def _parse_ref(text, pkg):
    m = _REF1.match(text)
    if m:
        return f"entity.{pkg}.{m.group(2)}"
    m = _REF2.match(text)
    if m:
        return f"entity.{m.group(2)}.{m.group(4)}"
    m = _SRC.match(text)
    if m:
        return f"source.{pkg}.{m.group(2)}.{m.group(4)}"
    return None


# ---------------------------------------------------------------------------
# public types


@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: Optional[str] = None
    line: Optional[int] = None
    node: Optional[str] = None

    def __str__(self):
        head = f"{self.severity} {self.code}: {self.message}"
        if self.path is None:
            return head
        if self.line is None:
            return f"{self.path}: {head}"
        return f"{self.path}:{self.line}: {head}"


@dataclass
class CompileResult:
    manifest: Any = None
    diagnostics: list = field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# ---------------------------------------------------------------------------
# internal records


class _Col:
    __slots__ = ("name", "data", "src", "ltype", "text", "nullable", "doc", "ptr")


class _Info:
    def __init__(self, uid, name, enabled, package, doc, ptr):
        self.uid = uid
        self.name = name
        self.enabled = enabled
        self.package = package
        self.doc = doc
        self.ptr = ptr
        self.rel_path = _g(_g(doc, "ref"), "rel_path")
        self.schema = None
        self.recs = []
        self.colmap = {}
        self.has_cols = False
        self.pk = None
        self.uks = []
        self.fks = []
        self.checks = []
        self.indexes = []
        self.fk_specs = []
        self.extra = {}
        self.enf = None

    def key_set(self):
        out = set()
        if self.pk is not None:
            out.add(tuple(str(c).lower() for c in self.pk[1]))
        for u in self.uks:
            out.add(tuple(str(c).lower() for c in u[1]))
        return out


# ---------------------------------------------------------------------------
# compiler


class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.mfl = _dep("model-file-loader", "model_file_loader", repo_root)
        self.ms = _dep("model-schema", "model_schema", repo_root)
        self.pc = _dep("project-config", "project_config", repo_root)
        self.ts = _dep("type-system", "type_system", repo_root)
        self.mt = _dep("manifest-types", "manifest_types", repo_root)
        self.pdefaults = _g(project, "defaults") or {}
        self.diags = []
        self.domains = {}
        self.templates = {}
        self.declared = {}
        self.by_uid = {}
        self._fc_cache = {}

    # -- diagnostics -------------------------------------------------------

    def add(self, code, message, doc, ptr, node, severity="error"):
        path = _g(_g(doc, "ref"), "rel_path")
        line = self.mfl.line_of(doc, ptr)
        self.diags.append(Diagnostic(severity, code, message, path, line, node))

    # -- definitions ---------------------------------------------------------

    def _folder(self, pkg, rel_dir):
        key = (pkg, rel_dir)
        if key not in self._fc_cache:
            self._fc_cache[key] = self.pc.folder_config(self.project, pkg, rel_dir)
        return self._fc_cache[key]

    def _define(self, table, kind, pkg, d, doc, ptr):
        key = (pkg.lower(), d["name"].lower())
        if key in table:
            self.add("E201", f"{kind} {d['name']} is already declared in package {pkg}",
                     doc, ptr, None)
        else:
            table[key] = (doc, ptr, d, pkg)

    def _declare(self, uid, doc, ptr):
        key = uid.lower()
        if key in self.declared:
            first = self.declared[key]
            self.add("E201", f"{uid} is already declared in "
                     f"{_g(_g(first, 'ref'), 'rel_path')}", doc, ptr, uid)
            return False
        self.declared[key] = doc
        return True

    @staticmethod
    def _resolve(table, pkg, text):
        if "." in text:
            p, n = text.split(".", 1)
        else:
            p, n = pkg, text
        return table.get((p.lower(), n.lower()))

    # -- columns -------------------------------------------------------------

    def _column(self, cd, doc, ptr, pkg, owner, uid, domain_checks):
        rec = _Col()
        rec.name = cd["name"]
        rec.doc = doc
        rec.ptr = ptr
        merged = dict(cd)
        src = {k: (doc, f"{ptr}/{k}") for k in cd}
        if "domain" in cd:
            dom = self._resolve(self.domains, pkg, cd["domain"])
            if dom is None:
                self.add("E203", f"unknown domain {cd['domain']}", doc,
                         f"{ptr}/domain", uid)
            else:
                ddoc, dptr, dd, _ = dom
                for k in _DOMAIN_KEYS:
                    if k not in cd and k in dd:
                        merged[k] = dd[k]
                        src[k] = (ddoc, f"{dptr}/{k}")
                for n, expr in enumerate(dd.get("checks") or [], 1):
                    domain_checks.append(
                        (f"ck_{owner}_{rec.name}_{n}",
                         expr.replace("{column}", rec.name),
                         ddoc, f"{dptr}/checks/{n - 1}"))
        rec.data = merged
        rec.src = src
        rec.ltype = None
        rec.text = None
        if "type" in merged:
            try:
                rec.ltype = self.ts.parse_type(merged["type"])
                rec.text = self.ts.format_type(rec.ltype)
            except self.ts.TypeParseError as e:
                tdoc, tptr = src["type"]
                self.add("E205", str(e), tdoc, tptr, uid)
        if (merged.get("identity") and rec.ltype is not None
                and _g(rec.ltype, "name") not in _INT_TYPES):
            idoc, iptr = src["identity"]
            self.add("E213", f"identity column {rec.name} has type {rec.text}, "
                     "not smallint, integer or bigint", idoc, iptr, uid)
        dv = merged.get("default")
        if dv is not None and not _DEFAULT_RE.match(str(dv)):
            ddoc2, dptr2 = src["default"]
            self.add("E215", f"invalid default {dv} for column {rec.name}",
                     ddoc2, dptr2, uid)
        rec.nullable = merged.get("nullable") is not False
        return rec

    def _make_column(self, rec):
        d = rec.data
        av = d.get("accepted_values")
        return self.mt.Column(
            name=rec.name, type=rec.text, nullable=rec.nullable,
            default=d.get("default"), identity=bool(d.get("identity", False)),
            description=d.get("description", ""),
            classification=d.get("classification"),
            tags=list(d.get("tags") or []),
            accepted_values=None if av is None else list(av),
            meta=dict(d.get("meta") or {}),
            renamed_from=d.get("renamed_from"))

    def _own_columns(self, info, cols, doc, base, domain_checks):
        for j, cd in enumerate(cols):
            rec = self._column(cd, doc, f"{base}/columns/{j}", info.package,
                               info.name, info.uid, domain_checks)
            info.recs.append(rec)
            lk = rec.name.lower()
            if lk in info.colmap:
                self.add("E202", f"duplicate column {rec.name} in {info.name}",
                         doc, rec.ptr, info.uid)
            else:
                info.colmap[lk] = rec

    def _resolve_cols(self, items, colmap, check):
        names, recs, missing = [], [], []
        for written, d, p in items:
            rec = colmap.get(str(written).lower())
            if rec is None:
                names.append(written)
                recs.append(None)
                if check:
                    missing.append((written, d, p))
            else:
                names.append(rec.name)
                recs.append(rec)
        return names, recs, missing

    def _missing(self, missing, cname, info):
        for written, d, p in missing:
            self.add("E211", f"column {written} named by {cname} does not exist "
                     f"on {info.name}", d, p, info.uid)

    # -- keys ----------------------------------------------------------------

    def _build_keys(self, info, raw, base, doc, check):
        owner = info.name
        pk_raw = raw.get("primary_key")
        flags = [r for r in info.recs if r.data.get("primary_key")]
        items = None
        pk_name = "pk_" + owner
        pk_enf = None
        pk_ptr = base + "/primary_key"
        pk_doc = doc
        if pk_raw:
            if flags:
                self.add("E214", f"{owner} declares its primary key both with "
                         "primary_key and with column primary_key flags",
                         doc, pk_ptr, info.uid)
            if isinstance(pk_raw, dict):
                pk_name = pk_raw.get("name") or pk_name
                pk_enf = pk_raw.get("enforcement")
                items = [(c, doc, f"{pk_ptr}/columns/{k}")
                         for k, c in enumerate(pk_raw.get("columns") or [])]
            else:
                items = [(c, doc, f"{pk_ptr}/{k}") for k, c in enumerate(pk_raw)]
        elif flags:
            items = [(r.name, r.doc, r.ptr + "/primary_key") for r in flags]
            pk_doc, pk_ptr = flags[0].doc, flags[0].ptr + "/primary_key"
        if items is not None:
            names, recs, missing = self._resolve_cols(items, info.colmap, check)
            self._missing(missing, pk_name, info)
            for r in recs:
                if r is None:
                    continue
                if r.data.get("nullable") is True:
                    ndoc, nptr = r.src["nullable"]
                    self.add("E212", f"primary key column {r.name} of {owner} is "
                             "declared nullable", ndoc, nptr, info.uid)
                r.nullable = False
            info.pk = (pk_name, names, info.enf(pk_enf), pk_doc, pk_ptr)

        for u, uk in enumerate(raw.get("unique_keys") or []):
            uptr = f"{base}/unique_keys/{u}"
            items = [(c, doc, f"{uptr}/columns/{k}")
                     for k, c in enumerate(uk.get("columns") or [])]
            names, recs, missing = self._resolve_cols(items, info.colmap, check)
            kname = uk.get("name") or f"uq_{owner}_" + "_".join(str(n) for n in names)
            self._missing(missing, kname, info)
            info.uks.append((kname, names, info.enf(uk.get("enforcement")), doc, uptr))
        for r in info.recs:
            if r.data.get("unique"):
                info.uks.append((f"uq_{owner}_{r.name}", [r.name], info.enf(None),
                                 r.doc, r.ptr + "/unique"))

    # -- checks ----------------------------------------------------------------

    def _check_expr(self, info, cname, expr, doc, ptr):
        try:
            tree = sqlglot.parse_one(expr)
        except sqlglot.errors.SqlglotError as e:
            self.add("E216", f"check {cname} of {info.name} is not valid SQL: {e}",
                     doc, ptr, info.uid)
            return
        for c in tree.find_all(_exp.Column):
            if c.name.lower() not in info.colmap:
                self.add("E211", f"column {c.name} named by {cname} does not exist "
                         f"on {info.name}", doc, ptr, info.uid)

    # -- entities ----------------------------------------------------------------

    def _build_entity(self, doc, ptr, ent, uid):
        ref = _g(doc, "ref")
        pkg = _g(ref, "package")
        name = ent["name"]
        fc = self._folder(pkg, _g(ref, "rel_dir"))
        if ent.get("enabled") is not None:
            enabled = bool(ent["enabled"])
        else:
            fe = _fcv(fc, "enabled")
            enabled = fe is None or bool(fe)
        info = _Info(uid, name, enabled, pkg, doc, ptr)
        if not enabled:
            return info
        fenf = _fcv(fc, "enforcement")

        def enf(v):
            if v in (None, "auto"):
                return fenf or "auto"
            return v

        info.enf = enf
        info.schema = (ent.get("schema") or _fcv(fc, "schema")
                       or _g(self.pdefaults, "schema") or _g(self.target, "schema"))
        ftags = _fcv(fc, "tags")
        if isinstance(ftags, str):
            ftags = [ftags]
        tags = []
        for t in list(ftags or []) + list(ent.get("tags") or []):
            if t not in tags:
                tags.append(t)
        meta = dict(_fcv(fc, "meta") or {})
        meta.update(ent.get("meta") or {})
        subject_area = ent.get("subject_area")
        if subject_area is None:
            subject_area = _fcv(fc, "subject_area")
        owner = ent.get("owner")
        if owner is None:
            owner = _fcv(fc, "owner")

        domain_checks = []
        self._own_columns(info, ent.get("columns") or [], doc, ptr, domain_checks)
        for k, tref in enumerate(ent.get("templates") or []):
            tptr_ref = f"{ptr}/templates/{k}"
            t = self._resolve(self.templates, pkg, tref)
            if t is None:
                self.add("E204", f"unknown template {tref}", doc, tptr_ref, uid)
                continue
            tdoc, tptr, td, tpkg = t
            for m, cd in enumerate(td.get("columns") or []):
                lk = cd["name"].lower()
                if lk in info.colmap:
                    self.add("E218", f"template {tref} column {cd['name']} duplicates "
                             f"column {info.colmap[lk].name} of {name}",
                             doc, tptr_ref, uid)
                    continue
                rec = self._column(cd, tdoc, f"{tptr}/columns/{m}", tpkg, name, uid,
                                   domain_checks)
                info.colmap[lk] = rec
                info.recs.append(rec)
        info.has_cols = bool(info.recs)

        self._build_keys(info, ent, ptr, doc, True)

        for x, ix in enumerate(ent.get("indexes") or []):
            xptr = f"{ptr}/indexes/{x}"
            items = [(c, doc, f"{xptr}/columns/{k}")
                     for k, c in enumerate(ix.get("columns") or [])]
            names, recs, missing = self._resolve_cols(items, info.colmap, True)
            iname = ix.get("name") or f"ix_{name}_" + "_".join(str(n) for n in names)
            self._missing(missing, iname, info)
            info.indexes.append((iname, names, bool(ix.get("unique", False)), doc, xptr))

        unnamed = 0
        for k, ck in enumerate(ent.get("checks") or []):
            cptr = f"{ptr}/checks/{k}"
            cname = ck.get("name")
            if not cname:
                unnamed += 1
                cname = f"ck_{name}_{unnamed}"
            self._check_expr(info, cname, ck["expression"], doc, cptr + "/expression")
            info.checks.append((cname, ck["expression"], enf(ck.get("enforcement")),
                                doc, cptr))
        for cname, expr, ddoc, dptr in domain_checks:
            self._check_expr(info, cname, expr, ddoc, dptr)
            info.checks.append((cname, expr, enf(None), ddoc, dptr))

        for k, fk in enumerate(ent.get("foreign_keys") or []):
            info.fk_specs.append((fk, doc, f"{ptr}/foreign_keys/{k}", None))
        for r in info.recs:
            if r.data.get("references") is not None:
                info.fk_specs.append(({"references": r.data["references"]},
                                      r.doc, r.ptr, r))

        info.extra = dict(
            database=None, schema=info.schema, source_name=None,
            description=ent.get("description", ""), subject_area=subject_area,
            tags=tags, owner=owner, meta=meta,
            physical=dict(ent.get("physical") or {}),
            grants=[self.mt.Grant(privilege=g["privilege"], to=list(g["to"]))
                    for g in ent.get("grants") or []],
            renamed_from=ent.get("renamed_from"))
        return info

    # -- sources -------------------------------------------------------------------

    def _build_source(self, doc, ptr, src, tbl, uid):
        pkg = _g(_g(doc, "ref"), "package")
        info = _Info(uid, tbl["name"], True, pkg, doc, ptr)
        info.enf = lambda v: v or "auto"
        self._own_columns(info, tbl.get("columns") or [], doc, ptr, [])
        info.has_cols = bool(info.recs)
        self._build_keys(info, tbl, ptr, doc, info.has_cols)
        info.extra = dict(
            database=src.get("database"), schema=src["schema"],
            source_name=src["name"], description=tbl.get("description", ""))
        return info

    # -- foreign keys --------------------------------------------------------------------

    def _resolve_fks(self, info):
        counts = {}
        child_sets = set()
        if info.pk is not None:
            child_sets.add(frozenset(str(c).lower() for c in info.pk[1]))
        for u in info.uks:
            child_sets.add(frozenset(str(c).lower() for c in u[1]))
        for spec, d, p, crec in info.fk_specs:
            text = spec["references"]
            tuid = _parse_ref(text, info.package)
            tinfo = self.by_uid.get(tuid.lower()) if tuid is not None else None
            if tinfo is None:
                self.add("E206", f"unresolved reference {text}", d,
                         p + "/references", info.uid)
                continue
            if not tinfo.enabled:
                self.add("E207", f"reference {text} names the disabled entity "
                         f"{tinfo.uid}", d, p + "/references", info.uid)
                continue
            tpk = list(tinfo.pk[1]) if tinfo.pk is not None else []
            if crec is not None:
                if len(tpk) != 1:
                    self.add("E219", f"{text} has no single-column primary key for "
                             f"column {crec.name} to reference", d,
                             p + "/references", info.uid)
                    continue
                names, recs, missing = [crec.name], [crec], []
                rc_given = tpk
            else:
                items = [(c, d, f"{p}/columns/{k}")
                         for k, c in enumerate(spec.get("columns") or [])]
                names, recs, missing = self._resolve_cols(items, info.colmap, True)
                rc_given = spec.get("referenced_columns")
            key = tinfo.uid.lower()
            counts[key] = counts.get(key, 0) + 1
            fkname = spec.get("name") or (
                f"fk_{info.name}_{tinfo.name}"
                + (f"_{counts[key]}" if counts[key] > 1 else ""))
            self._missing(missing, fkname, info)

            if not tinfo.has_cols:
                if rc_given is None:
                    self.add("E208", f"foreign key {fkname} must give "
                             f"referenced_columns: {tinfo.uid} declares no columns",
                             d, p, info.uid)
                    rc = []
                else:
                    rc = list(rc_given)
                    if len(rc) != len(names):
                        self.add("E209", f"foreign key {fkname} has {len(names)} "
                                 f"columns but {len(rc)} referenced columns",
                                 d, p, info.uid)
            else:
                written = tpk if rc_given is None else rc_given
                rc, rrecs = [], []
                for c in written:
                    rr = tinfo.colmap.get(str(c).lower())
                    rc.append(rr.name if rr is not None else c)
                    rrecs.append(rr)
                if tuple(str(c).lower() for c in rc) not in tinfo.key_set():
                    self.add("E208", f"referenced columns ({', '.join(str(c) for c in rc)}) "
                             f"of {fkname} are not the primary key or a unique key "
                             f"of {tinfo.uid}", d, p, info.uid)
                if len(rc) != len(names):
                    self.add("E209", f"foreign key {fkname} has {len(names)} "
                             f"columns but {len(rc)} referenced columns",
                             d, p, info.uid)
                for cr, rr in zip(recs, rrecs):
                    if (cr is not None and rr is not None and cr.ltype is not None
                            and rr.ltype is not None
                            and not self.ts.fk_compatible(cr.ltype, rr.ltype)):
                        self.add("E210", f"foreign key {fkname} column {cr.name} "
                                 f"({cr.text}) is not compatible with "
                                 f"{tinfo.name}.{rr.name} ({rr.text})",
                                 d, p, info.uid)

            one = frozenset(str(c).lower() for c in names) in child_sets
            optional = spec.get("optional")
            if optional is None:
                optional = any(r.nullable for r in recs if r is not None)
            info.fks.append((dict(
                name=fkname, columns=list(names), ref_unique_id=tinfo.uid,
                referenced_columns=rc,
                on_delete=spec.get("on_delete") or "no_action",
                on_update=spec.get("on_update") or "no_action",
                cardinality=spec.get("cardinality")
                or ("one_to_one" if one else "many_to_one"),
                optional=bool(optional),
                enforcement=info.enf(spec.get("enforcement"))), d, p))

    # -- nodes -----------------------------------------------------------------------

    def _node(self, info, rtype):
        mt = self.mt
        pk = None
        if info.pk is not None:
            pk = mt.KeyConstraint(name=info.pk[0], columns=list(info.pk[1]),
                                  enforcement=info.pk[2])
        return mt.Node(
            unique_id=info.uid, resource_type=rtype, package=info.package,
            name=info.name,
            columns=[self._make_column(r) for r in info.recs],
            primary_key=pk,
            unique_keys=[mt.KeyConstraint(name=n, columns=list(c), enforcement=e)
                         for n, c, e, _, _ in info.uks],
            foreign_keys=[mt.ForeignKey(**kw) for kw, _, _ in info.fks],
            checks=[mt.Check(name=n, expression=x, enforcement=e)
                    for n, x, e, _, _ in info.checks],
            indexes=[mt.Index(name=n, columns=list(c), unique=u)
                     for n, c, u, _, _ in info.indexes],
            original_file_path=info.rel_path,
            **info.extra)

    # -- run ---------------------------------------------------------------------------

    def run(self, docs):
        project = self.project
        pname = _g(project, "name")
        valid = []
        for doc in docs:
            issues = self.ms.validate(_g(doc, "data"))
            if issues:
                for iss in issues:
                    self.add("E102", _g(iss, "message"), doc, _g(iss, "pointer"), None)
            else:
                valid.append(doc)

        entities, sources = [], []
        api_doc = None
        for doc in valid:
            data = _g(doc, "data")
            pkg = _g(_g(doc, "ref"), "package")
            for k, d in enumerate(data.get("domains") or []):
                self._define(self.domains, "domain", pkg, d, doc, f"/domains/{k}")
            for k, t in enumerate(data.get("templates") or []):
                self._define(self.templates, "template", pkg, t, doc, f"/templates/{k}")
            for k, e in enumerate(data.get("entities") or []):
                uid = f"entity.{pkg}.{e['name']}"
                ptr = f"/entities/{k}"
                if self._declare(uid, doc, ptr):
                    entities.append((doc, ptr, e, uid))
            for si, s in enumerate(data.get("sources") or []):
                for ti, t in enumerate(s.get("tables") or []):
                    uid = f"source.{pkg}.{s['name']}.{t['name']}"
                    ptr = f"/sources/{si}/tables/{ti}"
                    if self._declare(uid, doc, ptr):
                        sources.append((doc, ptr, s, t, uid))
            if "api" in data:
                if pkg == pname:
                    if api_doc is None:
                        api_doc = doc
                    else:
                        self.add("E410", "the project already has an api section in "
                                 f"{_g(_g(api_doc, 'ref'), 'rel_path')}",
                                 doc, "/api", None)
                else:
                    self.add("W411", f"the api section of package {pkg} is ignored",
                             doc, "/api", None, severity="warning")

        ent_infos = []
        for doc, ptr, e, uid in entities:
            info = self._build_entity(doc, ptr, e, uid)
            self.by_uid[uid.lower()] = info
            if info.enabled:
                ent_infos.append(info)
        src_infos = []
        for doc, ptr, s, t, uid in sources:
            info = self._build_source(doc, ptr, s, t, uid)
            self.by_uid[uid.lower()] = info
            src_infos.append(info)
        for info in ent_infos:
            self._resolve_fks(info)

        nodes = {}
        rk_seen = {}
        for info in ent_infos:
            node = self._node(info, "entity")
            nodes[info.uid] = node
            rk = str(self.mt.relation_key(node)).lower()
            if rk in rk_seen:
                self.add("E201", f"{info.uid} has the same relation as {rk_seen[rk]}",
                         info.doc, info.ptr, info.uid)
            else:
                rk_seen[rk] = info.uid
        for info in src_infos:
            nodes[info.uid] = self._node(info, "source")

        names_seen = {}
        for info in ent_infos:
            entries = []
            if info.pk is not None:
                entries.append((info.pk[0], info.pk[3], info.pk[4]))
            entries.extend((u[0], u[3], u[4]) for u in info.uks)
            entries.extend((kw["name"], d, p) for kw, d, p in info.fks)
            entries.extend((c[0], c[3], c[4]) for c in info.checks)
            entries.extend((x[0], x[3], x[4]) for x in info.indexes)
            sch = str(info.schema).lower()
            for cname, d, p in entries:
                key = (sch, str(cname).lower())
                if key in names_seen:
                    self.add("E217", f"constraint name {cname} is already used in "
                             f"schema {info.schema} by {names_seen[key]}",
                             d, p, info.uid)
                else:
                    names_seen[key] = info.uid

        manifest = None
        if not any(d.severity == "error" for d in self.diags):
            pd = self.pdefaults
            mkw = dict(
                metadata=self.mt.new_metadata(),
                project_name=pname,
                target_name=_g(self.target, "target_name"),
                adapter_type=_g(self.target, "type"),
                defaults={
                    "enforcement": _g(pd, "enforcement"),
                    "strict_constraints": _g(pd, "strict_constraints"),
                    "constraint_validation": _g(pd, "constraint_validation"),
                },
                nodes={uid: nodes[uid] for uid in sorted(nodes)})
            manifest = self.mt.Manifest(**mkw)
            if api_doc is not None:
                ac = _dep("api-compiler", "api_compiler", self.repo_root)
                res = ac.compile_api(_g(api_doc, "data")["api"], manifest, pname,
                                     repo_root=self.repo_root)
                issues = _g(res, "issues") or []
                for iss in issues:
                    p = _g(iss, "pointer")
                    line = self.mfl.line_of(api_doc, p)
                    while line is None and p:
                        p = p.rsplit("/", 1)[0]
                        line = self.mfl.line_of(api_doc, p)
                    self.diags.append(Diagnostic(
                        "error", _g(iss, "code"), _g(iss, "message"),
                        _g(_g(api_doc, "ref"), "rel_path"), line, None))
                if issues:
                    manifest = None
                else:
                    at = _dep("api-types", "api_types", self.repo_root)
                    manifest = self.mt.Manifest(**mkw, api=at.api_to_dict(_g(res, "api")))

        diags = sorted(self.diags, key=lambda d: (
            d.path or "", d.line if d.line is not None else 0, d.code))
        return CompileResult(manifest=manifest, diagnostics=diags)


# ---------------------------------------------------------------------------
# public API


def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    mfl = _dep("model-file-loader", "model_file_loader", repo_root)
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as e:
        path = _g(e, "path")
        if path is not None and os.path.isabs(path):
            path = os.path.relpath(path, _g(project, "project_dir")).replace(os.sep, "/")
        return CompileResult(manifest=None, diagnostics=[Diagnostic(
            "error", "E101", _g(e, "message"), path, _g(e, "line"), None)])
    return compile_documents(docs, project, target, repo_root=repo_root)
