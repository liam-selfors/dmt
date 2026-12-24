"""Model compiler: turns a project's RawDocuments into one validated Manifest."""

import copy
import dataclasses
import importlib.util
import os
import re
import sys
from typing import Any, Optional

import sqlglot
from sqlglot import exp as _exp
from sqlglot.errors import SqlglotError


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# --------------------------------------------------------------------------
# Public types
# --------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: Optional[str]
    line: Optional[int]
    node: Optional[str]

    def __str__(self):
        head = f"{self.severity} {self.code}: {self.message}"
        if self.path is None:
            return head
        if self.line is None:
            return f"{self.path}: {head}"
        return f"{self.path}:{self.line}: {head}"


@dataclasses.dataclass
class CompileResult:
    manifest: Any
    diagnostics: list

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# --------------------------------------------------------------------------
# Constants and scanners
# --------------------------------------------------------------------------

_DOMAIN_KEYS = ("type", "nullable", "description", "classification", "tags", "accepted_values")
_INT_TYPES = ("smallint", "integer", "bigint")
_DEFAULT_RE = re.compile(
    r"(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    r"|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date)",
    re.IGNORECASE,
)
_REF_RE = re.compile(r"""ref\(\s*(['"])([^'"]*)\1\s*(?:,\s*(['"])([^'"]*)\3\s*)?\)""")
_SRC_RE = re.compile(r"""source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)""")
_TAG_RE = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")
_CANT = "it can't be scanned"


def _close(text, j, q, backslash):
    """Index just past the closing quote q from j, or -1 when uncertain."""
    n = len(text)
    while j < n:
        c = text[j]
        if c == "\\" and backslash:
            if backslash == "bad":
                return -1
            j += 2
            continue
        if c == q:
            if text.startswith(q, j + 1):
                j += 2
                continue
            return j + 1
        j += 1
    return -1


def _raw_default_problem(text):
    if not text.strip():
        return "it is empty"
    if "\n" in text or "\r" in text:
        return "it spans more than one line"
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "eE" and text.startswith("'", i + 1):
            i = _close(text, i + 2, "'", "escape")
        elif ch == "'":
            i = _close(text, i + 1, "'", "bad")
        elif ch in "\"`":
            i = _close(text, i + 1, ch, None)
        elif ch == "$":
            m = _TAG_RE.match(text, i)
            if m is None:
                i += 1
                continue
            end = text.find(m.group(0), m.end())
            i = end + len(m.group(0)) if end >= 0 else -1
        elif ch == ";":
            return "; outside a string literal"
        elif text.startswith("--", i):
            return "-- outside a string literal"
        elif text.startswith("/*", i):
            return "/* outside a string literal"
        else:
            i += 1
        if i < 0:
            return _CANT
    return None


# --------------------------------------------------------------------------
# Internal records
# --------------------------------------------------------------------------

class _Col:
    def __init__(self, name, data, doc, ptr, pkg):
        self.name = name
        self.data = data
        self.doc = doc
        self.ptr = ptr
        self.pkg = pkg
        self.lt = None
        self.out = None
        self.explicit_nullable = False


class _Info:
    def __init__(self, uid, name, package, doc, ptr, data, folder):
        self.uid = uid
        self.name = name
        self.package = package
        self.doc = doc
        self.ptr = ptr
        self.data = data
        self.folder = folder
        self.enabled = True
        self.source = None
        self.cols = []
        self.colmap = {}
        self.domain_checks = []
        self.pk = None
        self.uks = []
        self.node = None
        self.schema = None
        self.records = {k: [] for k in ("pk", "uk", "fk", "ck", "ix")}


# --------------------------------------------------------------------------
# Compiler
# --------------------------------------------------------------------------

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.loader = _load("model-file-loader", "model_file_loader", repo_root)
        self.schema_mod = _load("model-schema", "model_schema", repo_root)
        self.pc = _load("project-config", "project_config", repo_root)
        self.ts = _load("type-system", "type_system", repo_root)
        self.mt = _load("manifest-types", "manifest_types", repo_root)
        self.diags = []
        self.type_cache = {}
        self.fc_cache = {}
        self.entities = {}
        self.entity_order = []
        self.sources = {}
        self.source_order = []
        self.domains = {}
        self.templates = {}
        self.api_docs = []

    # -- diagnostics -------------------------------------------------------

    def diag(self, code, message, doc, ptr, node, severity="error"):
        self.diags.append(Diagnostic(
            severity, code, message,
            _get(_get(doc, "ref"), "rel_path"),
            self.loader.line_of(doc, ptr), node))

    # -- driver ------------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = list(self.schema_mod.validate(_get(doc, "data")))
            for issue in issues:
                self.diag("E102", _get(issue, "message"), doc, _get(issue, "pointer"), None)
            if not issues:
                valid.append(doc)
        for doc in valid:
            self.register(doc)
        entities = [i for i in self.entity_order if i.enabled]
        for info in entities:
            self.build_entity(info)
        for info in self.source_order:
            self.build_source(info)
        for info in entities:
            self.build_fks(info)
        self.check_relations(entities)
        self.check_names(entities)
        manifest = self.manifest(entities + self.source_order)
        self.compile_api(manifest)
        self.diags.sort(key=lambda d: (d.path or "", d.line if d.line is not None else 0, d.code))
        result = CompileResult(manifest, self.diags)
        if not result.ok:
            result.manifest = None
        return result

    # -- registration ------------------------------------------------------

    def folder(self, pkg, rel_dir):
        key = (pkg, rel_dir)
        if key not in self.fc_cache:
            fc = self.pc.folder_config(self.project, pkg, rel_dir)
            self.fc_cache[key] = {str(k).lstrip("+"): v for k, v in fc.items()}
        return self.fc_cache[key]

    def claim(self, table, key, value, doc, ptr, message, node):
        if key in table:
            self.diag("E201", message, doc, ptr, node)
            return False
        table[key] = value
        return True

    def register(self, doc):
        data = _get(doc, "data")
        ref = _get(doc, "ref")
        pkg = _get(ref, "package")
        for k, dm in enumerate(data.get("domains", [])):
            self.claim(self.domains, (pkg.lower(), dm["name"].lower()), (doc, f"/domains/{k}", dm),
                       doc, f"/domains/{k}/name", f"duplicate domain {pkg}.{dm['name']}", None)
        for k, tp in enumerate(data.get("templates", [])):
            self.claim(self.templates, (pkg.lower(), tp["name"].lower()), (doc, f"/templates/{k}", tp),
                       doc, f"/templates/{k}/name", f"duplicate template {pkg}.{tp['name']}", None)
        entities = data.get("entities", [])
        if entities:
            fc = self.folder(pkg, _get(ref, "rel_dir"))
        for i, ent in enumerate(entities):
            uid = f"entity.{pkg}.{ent['name']}"
            info = _Info(uid, ent["name"], pkg, doc, f"/entities/{i}", ent, fc)
            if not self.claim(self.entities, uid.lower(), info, doc, f"/entities/{i}/name",
                              f"duplicate entity {uid}", uid):
                continue
            fe = fc.get("enabled")
            info.enabled = ent.get("enabled", fe is None or bool(fe))
            self.entity_order.append(info)
        for s, src in enumerate(data.get("sources", [])):
            for t, tbl in enumerate(src.get("tables", [])):
                uid = f"source.{pkg}.{src['name']}.{tbl['name']}"
                ptr = f"/sources/{s}/tables/{t}"
                info = _Info(uid, tbl["name"], pkg, doc, ptr, tbl, {})
                info.source = src
                if self.claim(self.sources, uid.lower(), info, doc, ptr + "/name",
                              f"duplicate source table {uid}", uid):
                    self.source_order.append(info)
        if "api" in data:
            self.api_docs.append(doc)

    # -- columns -----------------------------------------------------------

    def lookup(self, table, ref, pkg):
        pkg_name, _, name = ref.rpartition(".")
        return table.get(((pkg_name or pkg).lower(), name.lower()))

    def parse(self, text):
        hit = self.type_cache.get(text)
        if hit is None:
            try:
                lt = self.ts.parse_type(text)
                hit = (lt, self.ts.format_type(lt), None)
            except self.ts.TypeParseError as e:
                hit = (None, None, str(e))
            self.type_cache[text] = hit
        return hit

    def add_column(self, info, col):
        low = col.name.lower()
        if low in info.colmap:
            self.diag("E202", f"duplicate column {col.name} in {info.name}", col.doc, col.ptr + "/name", info.uid)
        else:
            info.colmap[low] = col
        info.cols.append(col)

    def column(self, c, cdoc, cptr, cpkg, info):
        name = c["name"]
        merged = dict(c)
        tdoc, tptr = cdoc, cptr + "/type"
        if "domain" in c:
            found = self.lookup(self.domains, c["domain"], cpkg)
            if found is None:
                self.diag("E203", f"unknown domain {c['domain']}", cdoc, cptr + "/domain", info.uid)
            else:
                ddoc, dptr, ddata = found
                for k in _DOMAIN_KEYS:
                    if k in ddata:
                        merged.setdefault(k, ddata[k])
                tdoc, tptr = ddoc, dptr + "/type"
                for n, expr in enumerate(ddata.get("checks", []), 1):
                    info.domain_checks.append(
                        (f"ck_{info.name}_{name}_{n}", expr.replace("{column}", name), cdoc, cptr + "/domain"))
        col = _Col(name, merged, cdoc, cptr, cpkg)
        fmt = None
        text = merged.get("type")
        if text is not None:
            lt, fmt, err = self.parse(text)
            if err is not None:
                self.diag("E205", err, tdoc, tptr, info.uid)
            col.lt = lt
        default, is_sql = self.default(merged, cdoc, cptr, name, info)
        identity = merged.get("identity", False)
        if identity and col.lt is not None and _get(col.lt, "name") not in _INT_TYPES:
            self.diag("E213", f"column {name} of {info.name} is an identity, but its type {fmt} "
                      f"is not smallint, integer or bigint", cdoc, cptr + "/identity", info.uid)
        col.explicit_nullable = c.get("nullable") is True
        col.out = self.mt.Column(
            name=name, type=fmt, nullable=merged.get("nullable", True), default=default,
            identity=identity, description=merged.get("description", ""),
            classification=merged.get("classification"), tags=list(merged.get("tags", [])),
            accepted_values=copy.deepcopy(merged.get("accepted_values")),
            meta=copy.deepcopy(merged.get("meta", {})), renamed_from=merged.get("renamed_from"),
            default_sql=is_sql)
        return col

    def default(self, merged, cdoc, cptr, cname, info):
        value = merged.get("default")
        if value is None:
            return None, False
        ptr = cptr + "/default"
        if isinstance(value, dict):
            text = value["sql"]
            reason = _raw_default_problem(text)
            if reason is not None:
                self.diag("E215", f"column {cname} of {info.name} has an unsafe raw default: {reason}",
                          cdoc, ptr, info.uid)
                return None, False
            return text, True
        texts = _get(cdoc, "scalar_texts", {})
        if isinstance(value, bool):
            st = texts.get(ptr)
            if st is not None and st.lower() not in ("true", "false"):
                self.diag("E215", f"column {cname} of {info.name} has the default {st}, which YAML reads "
                          f"as a boolean; quote it, or write true or false", cdoc, ptr, info.uid)
                return None, False
            return ("true" if value else "false"), False
        if isinstance(value, int):
            text = texts.get(ptr, str(value))
        elif isinstance(value, float):
            text = texts.get(ptr, repr(value))
        else:
            text = value
        if _DEFAULT_RE.fullmatch(text) is None:
            self.diag("E215", f"column {cname} of {info.name} has the default {text}, which is not a "
                      f"literal, true, false, null, current_timestamp or current_date", cdoc, ptr, info.uid)
            return None, False
        return text, False

    # -- keys and constraints ----------------------------------------------

    def enf(self, info, value):
        return value if value and value != "auto" else (info.folder.get("enforcement") or "auto")

    def resolve(self, info, items):
        out, missing = [], []
        for nm, d, p in items:
            col = info.colmap.get(str(nm).lower())
            out.append(nm if col is None else col.name)
            if col is None and info.cols:
                missing.append((nm, d, p))
        return out, missing

    def missing(self, info, missing, cname):
        for nm, d, p in missing:
            self.diag("E211", f"column {nm} of {cname} does not exist on {info.name}", d, p, info.uid)

    def keys(self, info):
        d, doc, ptr, ename = info.data, info.doc, info.ptr, info.name
        pkv = d.get("primary_key")
        long_form = isinstance(pkv, dict)
        spec = pkv if long_form else {"columns": pkv or []}
        base = ptr + ("/primary_key/columns" if long_form else "/primary_key")
        items = [(n, doc, f"{base}/{k}") for k, n in enumerate(spec.get("columns", []))]
        flags = [c for c in info.cols if c.data.get("primary_key") is True]
        where = (doc, ptr + "/primary_key")
        if items and flags:
            self.diag("E214", f"{ename} declares its primary key both on the entity and on its columns",
                      doc, ptr + "/primary_key", info.uid)
        if not items:
            items = [(c.name, c.doc, c.ptr + "/primary_key") for c in flags]
            where = items[0][1:] if items else where
        out_pk = None
        if items:
            resolved, missing = self.resolve(info, items)
            name = spec.get("name") or f"pk_{ename}"
            self.missing(info, missing, name)
            info.pk = resolved
            out_pk = self.mt.KeyConstraint(name=name, columns=resolved,
                                           enforcement=self.enf(info, spec.get("enforcement")))
            info.records["pk"].append((name,) + tuple(where))
            for cn in resolved:
                col = info.colmap.get(cn.lower())
                if col is None:
                    continue
                if col.explicit_nullable:
                    self.diag("E212", f"column {col.name} of {ename} is in the primary key {name} "
                              f"but is declared nullable: true", col.doc, col.ptr + "/nullable", info.uid)
                col.out.nullable = False
        out_uks = []
        for k, uk in enumerate(d.get("unique_keys", [])):
            ubase = f"{ptr}/unique_keys/{k}"
            resolved, missing = self.resolve(
                info, [(n, doc, f"{ubase}/columns/{m}") for m, n in enumerate(uk["columns"])])
            name = uk.get("name") or "_".join(["uq", ename] + [str(x) for x in resolved])
            self.missing(info, missing, name)
            info.uks.append(resolved)
            out_uks.append(self.mt.KeyConstraint(name=name, columns=resolved,
                                                 enforcement=self.enf(info, uk.get("enforcement"))))
            info.records["uk"].append((name, doc, ubase))
        for c in info.cols:
            if c.data.get("unique") is True:
                name = f"uq_{ename}_{c.name}"
                info.uks.append([c.name])
                out_uks.append(self.mt.KeyConstraint(name=name, columns=[c.name],
                                                     enforcement=self.enf(info, None)))
                info.records["uk"].append((name, c.doc, c.ptr + "/unique"))
        return out_pk, out_uks

    def check(self, info, name, expr, doc, ptr):
        try:
            tree = sqlglot.parse_one(expr)
        except SqlglotError:
            self.diag("E216", f"check {name} of {info.name} is not valid SQL: {expr}", doc, ptr, info.uid)
            return
        for col in tree.find_all(_exp.Column):
            if col.name.lower() not in info.colmap:
                self.diag("E211", f"column {col.name} of check {name} does not exist on {info.name}",
                          doc, ptr, info.uid)

    # -- nodes -------------------------------------------------------------

    def build_entity(self, info):
        ent, fc, doc, ptr, ename = info.data, info.folder, info.doc, info.ptr, info.name
        for j, c in enumerate(ent.get("columns", [])):
            self.add_column(info, self.column(c, doc, f"{ptr}/columns/{j}", info.package, info))
        for t, tref in enumerate(ent.get("templates", [])):
            tptr = f"{ptr}/templates/{t}"
            found = self.lookup(self.templates, tref, info.package)
            if found is None:
                self.diag("E204", f"unknown template {tref}", doc, tptr, info.uid)
                continue
            tdoc, tbase, tdata = found
            tpkg = _get(_get(tdoc, "ref"), "package")
            for j, c in enumerate(tdata.get("columns", [])):
                if c["name"].lower() in info.colmap:
                    self.diag("E218", f"column {c['name']} of template {tref} is already a column of {ename}",
                              doc, tptr, info.uid)
                    continue
                self.add_column(info, self.column(c, tdoc, f"{tbase}/columns/{j}", tpkg, info))
        pk, uks = self.keys(info)
        indexes = []
        for k, ix in enumerate(ent.get("indexes", [])):
            ibase = f"{ptr}/indexes/{k}"
            resolved, missing = self.resolve(
                info, [(n, doc, f"{ibase}/columns/{m}") for m, n in enumerate(ix["columns"])])
            name = ix.get("name") or "_".join(["ix", ename] + [str(x) for x in resolved])
            self.missing(info, missing, name)
            indexes.append(self.mt.Index(name=name, columns=resolved, unique=ix.get("unique", False)))
            info.records["ix"].append((name, doc, ibase))
        checks = []
        n = 0
        for k, ck in enumerate(ent.get("checks", [])):
            cbase = f"{ptr}/checks/{k}"
            name = ck.get("name")
            if name is None:
                n += 1
                name = f"ck_{ename}_{n}"
            self.check(info, name, ck["expression"], doc, cbase + "/expression")
            checks.append(self.mt.Check(name=name, expression=ck["expression"],
                                        enforcement=self.enf(info, ck.get("enforcement"))))
            info.records["ck"].append((name, doc, cbase))
        for name, expr, cdoc, cptr in info.domain_checks:
            self.check(info, name, expr, cdoc, cptr)
            checks.append(self.mt.Check(name=name, expression=expr, enforcement=self.enf(info, None)))
            info.records["ck"].append((name, cdoc, cptr))
        tags = []
        for tag in list(fc.get("tags") or []) + list(ent.get("tags", [])):
            if tag not in tags:
                tags.append(tag)
        defaults = _get(self.project, "defaults")
        info.schema = (ent.get("schema") or fc.get("schema") or defaults.get("schema")
                       or _get(self.target, "schema"))
        meta = copy.deepcopy(fc.get("meta") or {})
        meta.update(copy.deepcopy(ent.get("meta", {})))
        info.node = self.mt.Node(
            unique_id=info.uid, resource_type="entity", package=info.package, name=ename,
            schema=info.schema, description=ent.get("description", ""),
            subject_area=ent.get("subject_area", fc.get("subject_area")), tags=tags,
            owner=ent.get("owner", fc.get("owner")), meta=meta,
            columns=[c.out for c in info.cols], primary_key=pk, unique_keys=uks, foreign_keys=[],
            checks=checks, indexes=indexes, physical=copy.deepcopy(ent.get("physical", {})),
            grants=[self.mt.Grant(privilege=g["privilege"], to=list(g["to"])) for g in ent.get("grants", [])],
            renamed_from=ent.get("renamed_from"),
            original_file_path=_get(_get(info.doc, "ref"), "rel_path"))

    def build_source(self, info):
        tbl, src = info.data, info.source
        for j, c in enumerate(tbl.get("columns", [])):
            self.add_column(info, self.column(c, info.doc, f"{info.ptr}/columns/{j}", info.package, info))
        pk, uks = self.keys(info)
        info.node = self.mt.Node(
            unique_id=info.uid, resource_type="source", package=info.package, name=info.name,
            database=src.get("database"), schema=src["schema"], source_name=src["name"],
            description=tbl.get("description", ""), columns=[c.out for c in info.cols],
            primary_key=pk, unique_keys=uks,
            original_file_path=_get(_get(info.doc, "ref"), "rel_path"))

    # -- foreign keys ------------------------------------------------------

    def resolve_ref(self, text, pkg):
        m = _REF_RE.fullmatch(text)
        if m:
            p, name = (m.group(2), m.group(4)) if m.group(4) is not None else (pkg, m.group(2))
            return self.entities.get(f"entity.{p}.{name}".lower())
        m = _SRC_RE.fullmatch(text)
        if m:
            return self.sources.get(f"source.{pkg}.{m.group(2)}.{m.group(4)}".lower())
        return None

    def ref_columns(self, info, fk, tgt, name, doc, base):
        rc = fk.get("referenced_columns")
        lenient = not tgt.cols
        if rc is None and lenient:
            self.diag("E208", f"foreign key {name} of {info.name} must list referenced_columns, "
                      f"as {tgt.uid} declares no columns", doc, base, info.uid)
            return [], False
        refcols = list(tgt.pk or []) if rc is None else list(rc)
        if not lenient:
            want = [str(x).lower() for x in refcols]
            keys = ([tgt.pk] if tgt.pk else []) + tgt.uks
            match = next((key for key in keys if [x.lower() for x in key] == want), None)
            if match is None:
                self.diag("E208", f"foreign key {name} of {info.name}: referenced columns "
                          f"[{', '.join(str(x) for x in refcols)}] are not the primary key or a unique key "
                          f"of {tgt.uid}", doc, base, info.uid)
                return refcols, False
            refcols = list(match)
        if len(refcols) != len(fk["columns"]):
            self.diag("E209", f"foreign key {name} of {info.name} has {len(fk['columns'])} columns but "
                      f"{len(refcols)} referenced columns", doc, base, info.uid)
            return refcols, False
        return refcols, True

    def build_fks(self, info):
        entries = []
        for k, fk in enumerate(info.data.get("foreign_keys", [])):
            base = f"{info.ptr}/foreign_keys/{k}"
            entries.append((fk, info.doc, base, base + "/references", info.package, None))
        for c in info.cols:
            if c.data.get("references") is not None:
                p = c.ptr + "/references"
                entries.append(({"columns": [c.name], "references": c.data["references"]},
                                c.doc, p, p, c.pkg, c))
        child_keys = [set(x.lower() for x in key) for key in ([info.pk] if info.pk else []) + info.uks]
        counts = {}
        for fk, doc, base, rptr, pkg, short in entries:
            text = fk["references"]
            tgt = self.resolve_ref(text, pkg)
            if tgt is None:
                self.diag("E206", f"unresolved reference {text}", doc, rptr, info.uid)
                continue
            if not tgt.enabled:
                self.diag("E207", f"reference {text} names the disabled entity {tgt.uid}", doc, rptr, info.uid)
                continue
            n = counts[tgt.uid.lower()] = counts.get(tgt.uid.lower(), 0) + 1
            name = fk.get("name") or f"fk_{info.name}_{tgt.name}" + (f"_{n}" if n > 1 else "")
            if short is not None:
                if tgt.pk is None or len(tgt.pk) != 1:
                    self.diag("E219", f"column {short.name} of {info.name} references {text}, whose primary "
                              f"key is not exactly one column", doc, rptr, info.uid)
                    continue
                child, missing, refcols, ok = [short.name], [], list(tgt.pk), True
            else:
                child, missing = self.resolve(
                    info, [(nm, doc, f"{base}/columns/{m}") for m, nm in enumerate(fk["columns"])])
                self.missing(info, missing, name)
                refcols, ok = self.ref_columns(info, fk, tgt, name, doc, base)
            if ok and not missing and tgt.cols:
                for cn, rn in zip(child, refcols):
                    cc = info.colmap[cn.lower()]
                    pc = tgt.colmap.get(str(rn).lower())
                    plt = pc.lt if pc is not None else None
                    if cc.lt is not None and plt is not None and not self.ts.fk_compatible(cc.lt, plt):
                        self.diag("E210", f"foreign key {name} of {info.name}: column {cc.name} "
                                  f"({cc.out.type}) is not compatible with {tgt.name}.{pc.name} "
                                  f"({pc.out.type})", doc, base, info.uid)
            low = set(c.lower() for c in child)
            optional = fk["optional"] if "optional" in fk else any(
                info.colmap[c.lower()].out.nullable for c in child if c.lower() in info.colmap)
            info.node.foreign_keys.append(self.mt.ForeignKey(
                name=name, columns=child, ref_unique_id=tgt.uid, referenced_columns=refcols,
                on_delete=fk.get("on_delete") or "no_action", on_update=fk.get("on_update") or "no_action",
                cardinality=fk.get("cardinality") or ("one_to_one" if low in child_keys else "many_to_one"),
                optional=optional, enforcement=self.enf(info, fk.get("enforcement"))))
            info.records["fk"].append((name, doc, base))

    # -- cross-node checks -------------------------------------------------

    def check_relations(self, entities):
        seen = {}
        for info in entities:
            rk = self.mt.relation_key(info.node)
            if rk in seen:
                self.diag("E201", f"entity {info.uid} has the same relation {rk} as {seen[rk]}",
                          info.doc, info.ptr + "/name", info.uid)
            else:
                seen[rk] = info.uid

    def check_names(self, entities):
        seen = set()
        for info in entities:
            sch = info.schema.lower()
            for kind in ("pk", "uk", "fk", "ck", "ix"):
                for name, doc, ptr in info.records[kind]:
                    key = (sch, name.lower())
                    if key in seen:
                        self.diag("E217", f"constraint name {name} is already used in schema {info.schema}",
                                  doc, ptr, info.uid)
                    else:
                        seen.add(key)

    # -- manifest and api --------------------------------------------------

    def manifest(self, infos):
        defaults = _get(self.project, "defaults")
        return self.mt.Manifest(
            metadata=self.mt.new_metadata(), project_name=_get(self.project, "name"),
            target_name=_get(self.target, "target_name"), adapter_type=_get(self.target, "type"),
            defaults={"enforcement": defaults["enforcement"],
                      "strict_constraints": defaults["strict_constraints"],
                      "constraint_validation": defaults["constraint_validation"]},
            nodes={i.uid: i.node for i in sorted(infos, key=lambda i: i.uid)})

    def compile_api(self, manifest):
        pname = _get(self.project, "name")
        own = []
        for doc in self.api_docs:
            pkg = _get(_get(doc, "ref"), "package")
            if pkg != pname:
                self.diag("W411", f"the api section of package {pkg} is ignored", doc, "/api", None,
                          severity="warning")
            elif own:
                self.diag("E410", f"the project already has an api section in "
                          f"{_get(_get(own[0], 'ref'), 'rel_path')}", doc, "/api", None)
            else:
                own.append(doc)
        if not own or any(d.severity == "error" for d in self.diags):
            return
        api_compiler = _load("api-compiler", "api_compiler", self.repo_root)
        doc = own[0]
        result = api_compiler.compile_api(_get(doc, "data")["api"], manifest, pname, repo_root=self.repo_root)
        issues = list(_get(result, "issues"))
        for issue in issues:
            ptr = _get(issue, "pointer")
            while ptr and self.loader.line_of(doc, ptr) is None:
                ptr = ptr.rpartition("/")[0]
            self.diag(_get(issue, "code"), _get(issue, "message"), doc, ptr, None)
        if not issues:
            api_types = _load("api-types", "api_types", self.repo_root)
            manifest.api = api_types.api_to_dict(_get(result, "api"))


# --------------------------------------------------------------------------
# Entry points
# --------------------------------------------------------------------------

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(docs)


def compile_project(project, target, *, repo_root=None):
    loader = _load("model-file-loader", "model_file_loader", repo_root)
    try:
        docs = loader.load_all(project, target=target, repo_root=repo_root)
    except loader.LoadError as e:
        path = _get(e, "path")
        if path is not None and os.path.isabs(path):
            path = os.path.relpath(path, _get(project, "project_dir")).replace(os.sep, "/")
        return CompileResult(None, [Diagnostic("error", "E101", _get(e, "message"), path,
                                               _get(e, "line"), None)])
    return compile_documents(docs, project, target, repo_root=repo_root)
