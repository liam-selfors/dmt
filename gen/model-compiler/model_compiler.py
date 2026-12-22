"""Model compiler: turns a project's RawDocuments into one validated Manifest."""
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlglot
from sqlglot import exp as _exp
from sqlglot.errors import SqlglotError


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return os.path.dirname(d)


def _load(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, modname + ".py")
    cur = sys.modules.get(modname)
    cur_file = getattr(cur, "__file__", None)
    if cur_file and os.path.realpath(cur_file) == os.path.realpath(path):
        return cur
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _g(o, k, default=None):
    if isinstance(o, dict):
        return o.get(k, default)
    return getattr(o, k, default)


# ---------------------------------------------------------------- public types

@dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: Optional[str] = None
    line: Optional[int] = None
    node: Optional[str] = None

    def __str__(self):
        head = ""
        if self.path is not None:
            head = self.path + (f":{self.line}" if self.line is not None else "") + ": "
        return f"{head}{self.severity} {self.code}: {self.message}"


@dataclass
class CompileResult:
    manifest: Any
    diagnostics: list = field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# ---------------------------------------------------------------- helpers

_DEFAULT_RE = re.compile(
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date",
    re.I)
_REF1 = re.compile(r"""\s*ref\(\s*(['"])([^'"]*)\1\s*\)\s*""")
_REF2 = re.compile(r"""\s*ref\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*""")
_SRC = re.compile(r"""\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*""")
_DOMAIN_KEYS = {"type", "nullable", "description", "classification", "tags", "accepted_values"}
_INT_TYPES = ("smallint", "integer", "bigint")


def _ref_key(text, pkg):
    m = _REF1.fullmatch(text)
    if m:
        return f"entity.{pkg}.{m.group(2)}".lower()
    m = _REF2.fullmatch(text)
    if m:
        return f"entity.{m.group(2)}.{m.group(4)}".lower()
    m = _SRC.fullmatch(text)
    if m:
        return f"source.{pkg}.{m.group(2)}.{m.group(4)}".lower()
    return None


def _find(table, ref, pkg):
    p, _, n = ref.rpartition(".")
    return table.get(f"{p or pkg}.{n}".lower())


def _fcv(fc, key):
    v = _g(fc, "+" + key)
    return _g(fc, key) if v is None else v


class _Doc:
    def __init__(self, raw):
        self.raw = raw
        self.ref = _g(raw, "ref")
        self.data = _g(raw, "data")
        self.pkg = _g(self.ref, "package")
        self.rel_path = _g(self.ref, "rel_path")
        self.rel_dir = _g(self.ref, "rel_dir")


class _Col:
    pass


class _Node:
    def __init__(self, uid, name, doc, base, data, is_source):
        self.uid = uid
        self.name = name
        self.doc = doc
        self.base = base
        self.data = data
        self.is_source = is_source
        self.fenf = None
        self.cols = []
        self.by_low = {}
        self.pk = None
        self.uks = []
        self.fks = []
        self.checks = []
        self.indexes = []
        self.sites_pk = []
        self.sites_uk = []
        self.sites_fk = []
        self.sites_ck = []
        self.sites_ix = []

    def enf(self, e):
        e = e or "auto"
        return self.fenf if e == "auto" and self.fenf else e


# ---------------------------------------------------------------- compiler

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.lf = _load("model-file-loader", "model_file_loader", repo_root)
        self.ms = _load("model-schema", "model_schema", repo_root)
        self.pc = _load("project-config", "project_config", repo_root)
        self.ts = _load("type-system", "type_system", repo_root)
        self.mt = _load("manifest-types", "manifest_types", repo_root)
        self.diags = []
        self.domains = {}
        self.templates = {}
        self.seen_nodes = {}
        self.entities = []
        self.sources = []
        self.nodes_by_key = {}
        self.disabled = set()
        self.fc_cache = {}

    # -- diagnostics
    def line(self, doc, ptr):
        while True:
            ln = self.lf.line_of(doc.raw, ptr)
            if ln is not None or not ptr:
                return ln
            ptr = ptr[:ptr.rfind("/")]

    def err(self, code, msg, doc, ptr, node=None, severity="error"):
        self.diags.append(Diagnostic(severity, code, msg, doc.rel_path, self.line(doc, ptr), node))

    def has_errors(self):
        return any(d.severity == "error" for d in self.diags)

    # -- main
    def run(self, docs):
        valid = []
        for raw in docs:
            doc = _Doc(raw)
            issues = self.ms.validate(doc.data)
            for iss in issues:
                self.diags.append(Diagnostic(
                    "error", "E102", _g(iss, "message"), doc.rel_path,
                    self.lf.line_of(raw, _g(iss, "pointer"))))
            if not issues:
                valid.append(doc)
        for doc in valid:
            self.collect_reusables(doc)
        for doc in valid:
            self.collect_nodes(doc)
        for n in self.entities + self.sources:
            self.build(n)
        for n in self.entities:
            self.build_fks(n)
        self.check_names()
        objs = {n.uid: self.to_node(n) for n in self.entities + self.sources}
        self.check_relations(objs)
        api_doc = self.find_api(valid)
        manifest = None
        if not self.has_errors():
            defs = _g(self.project, "defaults")
            manifest = self.mt.Manifest(
                metadata=self.mt.new_metadata(),
                project_name=_g(self.project, "name"),
                target_name=_g(self.target, "target_name"),
                adapter_type=_g(self.target, "type"),
                defaults={"enforcement": _g(defs, "enforcement"),
                          "strict_constraints": _g(defs, "strict_constraints"),
                          "constraint_validation": _g(defs, "constraint_validation")},
                nodes=dict(sorted(objs.items())),
                api=None)
            if api_doc is not None:
                manifest = self.compile_api(api_doc, manifest)
        self.diags.sort(key=lambda d: (d.path or "", d.line or 0, d.code))
        return CompileResult(None if self.has_errors() else manifest, self.diags)

    # -- declarations
    def collect_reusables(self, doc):
        for kind, table in (("domains", self.domains), ("templates", self.templates)):
            for i, item in enumerate(doc.data.get(kind) or []):
                label = f"{doc.pkg}.{item['name']}"
                if label.lower() in table:
                    self.err("E201", f"duplicate {kind[:-1]} {label}", doc, f"/{kind}/{i}/name")
                    continue
                table[label.lower()] = (item, doc, f"/{kind}/{i}")

    def claim(self, uid, doc, base):
        key = uid.lower()
        if key in self.seen_nodes:
            self.err("E201", f"duplicate unique id {uid}, first declared in {self.seen_nodes[key]}",
                     doc, base + "/name", uid)
            return False
        self.seen_nodes[key] = doc.rel_path
        return True

    def folder(self, doc):
        key = (doc.pkg, doc.rel_dir)
        if key not in self.fc_cache:
            self.fc_cache[key] = self.pc.folder_config(self.project, doc.pkg, doc.rel_dir) or {}
        return self.fc_cache[key]

    def collect_nodes(self, doc):
        pkg = doc.pkg
        defs = _g(self.project, "defaults")
        for i, ent in enumerate(doc.data.get("entities") or []):
            base = f"/entities/{i}"
            uid = f"entity.{pkg}.{ent['name']}"
            if not self.claim(uid, doc, base):
                continue
            fc = self.folder(doc)
            fe = _fcv(fc, "enabled")
            enabled = bool(ent["enabled"]) if "enabled" in ent else (fe is None or bool(fe))
            if not enabled:
                self.disabled.add(uid.lower())
                continue
            n = _Node(uid, ent["name"], doc, base, ent, False)
            n.schema = (ent.get("schema") or _fcv(fc, "schema") or _g(defs, "schema")
                        or _g(self.target, "schema"))
            n.database = None
            n.source_name = None
            n.tags = list(dict.fromkeys([*(_fcv(fc, "tags") or []), *(ent.get("tags") or [])]))
            n.subject_area = ent["subject_area"] if "subject_area" in ent else _fcv(fc, "subject_area")
            n.owner = ent["owner"] if "owner" in ent else _fcv(fc, "owner")
            n.meta = {**(_fcv(fc, "meta") or {}), **(ent.get("meta") or {})}
            n.fenf = _fcv(fc, "enforcement") or None
            self.entities.append(n)
            self.nodes_by_key[uid.lower()] = n
        for s, src in enumerate(doc.data.get("sources") or []):
            for t, tbl in enumerate(src.get("tables") or []):
                base = f"/sources/{s}/tables/{t}"
                uid = f"source.{pkg}.{src['name']}.{tbl['name']}"
                if not self.claim(uid, doc, base):
                    continue
                n = _Node(uid, tbl["name"], doc, base, tbl, True)
                n.schema = src["schema"]
                n.database = src.get("database")
                n.source_name = src["name"]
                n.tags = []
                n.subject_area = None
                n.owner = None
                n.meta = {}
                self.sources.append(n)
                self.nodes_by_key[uid.lower()] = n

    # -- columns, keys, checks, indexes
    def build(self, n):
        d = n.data
        recs = [(c, n.doc, f"{n.base}/columns/{j}", n.doc.pkg)
                for j, c in enumerate(d.get("columns") or [])]
        if not n.is_source:
            recs = self.expand_templates(n, recs)
        domain_checks = []
        for rec in recs:
            self.build_column(n, *rec, domain_checks)
        self.build_pk(n)
        self.build_uks(n)
        if not n.is_source:
            self.build_indexes(n)
            self.build_checks(n, domain_checks)

    def expand_templates(self, n, recs):
        names = {c["name"].lower() for c, _, _, _ in recs}
        for k, tref in enumerate(n.data.get("templates") or []):
            tptr = f"{n.base}/templates/{k}"
            found = _find(self.templates, tref, n.doc.pkg)
            if found is None:
                self.err("E204", f"unknown template {tref}", n.doc, tptr, n.uid)
                continue
            tdata, tdoc, tbase = found
            for j, c in enumerate(tdata.get("columns") or []):
                low = c["name"].lower()
                if low in names:
                    self.err("E218", f"column {c['name']} of template {tref} duplicates a column of {n.name}",
                             n.doc, tptr, n.uid)
                    continue
                names.add(low)
                recs.append((c, tdoc, f"{tbase}/columns/{j}", tdoc.pkg))
        return recs

    def build_column(self, n, c, doc, ptr, pkg, domain_checks):
        col = _Col()
        col.data = c
        col.doc = doc
        col.ptr = ptr
        col.name = c["name"]
        low = col.name.lower()
        if low in n.by_low:
            self.err("E202", f"duplicate column {col.name} in {n.name}", doc, ptr + "/name", n.uid)
        else:
            n.by_low[low] = col
        vals = dict(c)
        tdoc, tptr = doc, ptr + "/type"
        if "domain" in c:
            found = _find(self.domains, c["domain"], pkg)
            if found is None:
                self.err("E203", f"unknown domain {c['domain']}", doc, ptr + "/domain", n.uid)
            else:
                dd, ddoc, dptr = found
                for k in set(dd).intersection(_DOMAIN_KEYS).difference(c):
                    vals[k] = dd[k]
                tdoc, tptr = ddoc, dptr + "/type"
                for m, ex in enumerate(dd.get("checks") or [], 1):
                    domain_checks.append((f"ck_{n.name}_{col.name}_{m}",
                                          str(ex).replace("{column}", col.name),
                                          ddoc, f"{dptr}/checks/{m - 1}"))
        col.vals = vals
        col.ltype = None
        col.ftype = vals.get("type")
        if col.ftype is not None:
            try:
                col.ltype = self.ts.parse_type(col.ftype)
                col.ftype = self.ts.format_type(col.ltype)
            except self.ts.TypeParseError as e:
                col.ltype = None
                self.err("E205", str(e), tdoc, tptr, n.uid)
        col.nullable = vals.get("nullable", True)
        dv = c.get("default")
        if dv is not None and not _DEFAULT_RE.fullmatch(str(dv)):
            self.err("E215", f"column {col.name} of {n.name} has an invalid default: {dv}",
                     doc, ptr + "/default", n.uid)
        if c.get("identity") and col.ltype is not None and _g(col.ltype, "name") not in _INT_TYPES:
            self.err("E213", f"identity column {col.name} of {n.name} has type {col.ftype}, "
                             f"not smallint, integer or bigint", doc, ptr + "/identity", n.uid)
        n.cols.append(col)

    def resolve(self, n, names, ptrs, lenient):
        out, missing = [], []
        for nm, p in zip(names, ptrs):
            c = n.by_low.get(str(nm).lower())
            out.append(nm if c is None else c.name)
            if c is None and not lenient:
                missing.append((nm, p))
        return out, missing

    def report_missing(self, n, missing, label):
        for nm, p in missing:
            self.err("E211", f"column {nm} of {label} does not exist on {n.name}", n.doc, p, n.uid)

    def lenient(self, n):
        return n.is_source and not n.data.get("columns")

    def build_pk(self, n):
        decl = n.data.get("primary_key")
        flags = [c for c in n.cols if c.data.get("primary_key")]
        if decl:
            if flags:
                self.err("E214", f"{n.name} declares its primary key both on the entity and on columns",
                         n.doc, f"{n.base}/primary_key", n.uid)
            long = isinstance(decl, dict)
            form = decl if long else {"columns": decl}
            cptr = f"{n.base}/primary_key" + ("/columns" if long else "")
            names = form.get("columns") or []
            ptrs = [f"{cptr}/{k}" for k in range(len(names))]
            site = f"{n.base}/primary_key"
        elif flags:
            form = {}
            names = [c.name for c in flags]
            ptrs = [c.ptr + "/primary_key" for c in flags]
            site = ptrs[0]
        else:
            return
        cols, missing = self.resolve(n, names, ptrs, self.lenient(n))
        name = form.get("name") or f"pk_{n.name}"
        self.report_missing(n, missing, f"primary key {name}")
        n.pk = (name, cols, n.enf(form.get("enforcement")))
        n.sites_pk.append((name, n.doc, site))
        for nm in cols:
            c = n.by_low.get(str(nm).lower())
            if c is not None:
                if c.data.get("nullable") is True:
                    self.err("E212", f"primary key column {c.name} of {n.name} is declared nullable",
                             c.doc, c.ptr + "/nullable", n.uid)
                c.nullable = False

    def build_uks(self, n):
        for u, uk in enumerate(n.data.get("unique_keys") or []):
            ptr = f"{n.base}/unique_keys/{u}"
            names = uk.get("columns") or []
            cols, missing = self.resolve(n, names, [f"{ptr}/columns/{k}" for k in range(len(names))],
                                         self.lenient(n))
            name = uk.get("name") or "_".join(["uq", n.name, *map(str, cols)])
            self.report_missing(n, missing, f"unique key {name}")
            n.uks.append((name, cols, n.enf(uk.get("enforcement"))))
            n.sites_uk.append((name, n.doc, ptr))
        for c in n.cols:
            if c.data.get("unique"):
                name = f"uq_{n.name}_{c.name}"
                n.uks.append((name, [c.name], n.enf(None)))
                n.sites_uk.append((name, c.doc, c.ptr + "/unique"))

    def build_indexes(self, n):
        for x, ix in enumerate(n.data.get("indexes") or []):
            ptr = f"{n.base}/indexes/{x}"
            names = ix.get("columns") or []
            cols, missing = self.resolve(n, names, [f"{ptr}/columns/{k}" for k in range(len(names))], False)
            name = ix.get("name") or "_".join(["ix", n.name, *map(str, cols)])
            self.report_missing(n, missing, f"index {name}")
            n.indexes.append((name, cols, bool(ix.get("unique", False))))
            n.sites_ix.append((name, n.doc, ptr))

    def build_checks(self, n, domain_checks):
        unnamed = 0
        for k, ck in enumerate(n.data.get("checks") or []):
            name = ck.get("name")
            if not name:
                unnamed += 1
                name = f"ck_{n.name}_{unnamed}"
            ptr = f"{n.base}/checks/{k}"
            self.add_check(n, name, ck["expression"], n.enf(ck.get("enforcement")),
                           n.doc, ptr, ptr + "/expression")
        for name, ex, ddoc, dptr in domain_checks:
            self.add_check(n, name, ex, n.enf(None), ddoc, dptr, dptr)

    def add_check(self, n, name, expr, enf, doc, ptr, expr_ptr):
        n.checks.append((name, expr, enf))
        n.sites_ck.append((name, doc, ptr))
        try:
            tree = sqlglot.parse_one(expr)
        except SqlglotError:
            self.err("E216", f"check {name} of {n.name} is not valid SQL: {expr}", doc, expr_ptr, n.uid)
            return
        for cname in dict.fromkeys(c.name for c in tree.find_all(_exp.Column)):
            if cname.lower() not in n.by_low:
                self.err("E211", f"column {cname} of check {name} does not exist on {n.name}",
                         doc, expr_ptr, n.uid)

    # -- foreign keys
    def build_fks(self, n):
        counts = {}
        for f, fk in enumerate(n.data.get("foreign_keys") or []):
            ptr = f"{n.base}/foreign_keys/{f}"
            names = fk.get("columns") or []
            self.add_fk(n, counts, names, [f"{ptr}/columns/{k}" for k in range(len(names))],
                        fk["references"], fk, ptr, n.doc.pkg, False)
        for c in n.cols:
            r = c.data.get("references")
            if r is not None:
                self.add_fk(n, counts, [c.name], [c.ptr + "/name"], r, {}, c.ptr, c.doc.pkg, True)

    def add_fk(self, n, counts, names, ptrs, reftext, fk, ptr, pkg, shorthand):
        ref_ptr = ptr + "/references"
        key = _ref_key(reftext, pkg)
        t = self.nodes_by_key.get(key)
        if t is None:
            if key in self.disabled:
                self.err("E207", f"reference {reftext} names a disabled entity", n.doc, ref_ptr, n.uid)
            else:
                self.err("E206", f"unresolved reference {reftext}", n.doc, ref_ptr, n.uid)
            return
        cnt = counts.get(key, 0) + 1
        counts[key] = cnt
        name = fk.get("name") or f"fk_{n.name}_{t.name}" + (f"_{cnt}" if cnt > 1 else "")
        cols, missing = self.resolve(n, names, ptrs, False)
        self.report_missing(n, missing, f"foreign key {name}")
        pk_cols = list(t.pk[1]) if t.pk else []
        nocols = self.lenient(t)
        if shorthand:
            if len(pk_cols) != 1:
                self.err("E219", f"{reftext} does not have a single-column primary key", n.doc, ref_ptr, n.uid)
                return
            rc = pk_cols
        else:
            given = fk.get("referenced_columns")
            rc = list(given) if given else pk_cols
            rc_ptr = ptr + "/referenced_columns"
            if nocols:
                if not given:
                    self.err("E208", f"foreign key {name} must give referenced_columns: "
                                     f"source table {t.name} declares no columns", n.doc, rc_ptr, n.uid)
            else:
                low = [str(x).lower() for x in rc]
                match = next((k for k in [pk_cols] + [u[1] for u in t.uks]
                              if [str(x).lower() for x in k] == low), None)
                if match is None:
                    self.err("E208", f"referenced columns {', '.join(map(str, rc))} of foreign key {name} "
                                     f"are not the primary key or a unique key of {t.name}",
                             n.doc, rc_ptr, n.uid)
                else:
                    rc = list(match)
            if len(cols) != len(rc):
                self.err("E209", f"foreign key {name} has {len(cols)} columns but "
                                 f"{len(rc)} referenced columns", n.doc, ptr, n.uid)
        if not nocols:
            for cn, rn in zip(cols, rc):
                cc = n.by_low.get(str(cn).lower())
                pc = t.by_low.get(str(rn).lower())
                if cc is None or pc is None or cc.ltype is None or pc.ltype is None:
                    continue
                if not self.ts.fk_compatible(cc.ltype, pc.ltype):
                    self.err("E210", f"foreign key {name}: {n.name}.{cc.name} ({cc.ftype}) is not compatible "
                                     f"with {t.name}.{pc.name} ({pc.ftype})", n.doc, ref_ptr, n.uid)
        cset = {str(x).lower() for x in cols}
        child_keys = [k[1] for k in [n.pk, *n.uks] if k is not None]
        one = any(cset == {str(x).lower() for x in k} for k in child_keys)
        optional = fk.get("optional")
        if optional is None:
            optional = any(cc.nullable for cc in (n.by_low.get(str(x).lower()) for x in cols)
                           if cc is not None)
        n.fks.append(dict(
            name=name, columns=cols, ref_unique_id=t.uid, referenced_columns=rc,
            on_delete=fk.get("on_delete") or "no_action",
            on_update=fk.get("on_update") or "no_action",
            cardinality=fk.get("cardinality") or ("one_to_one" if one else "many_to_one"),
            optional=bool(optional), enforcement=n.enf(fk.get("enforcement"))))
        n.sites_fk.append((name, n.doc, ptr))

    # -- cross-entity checks
    def check_names(self):
        seen = {}
        for n in self.entities:
            for name, doc, ptr in n.sites_pk + n.sites_uk + n.sites_fk + n.sites_ck + n.sites_ix:
                key = (str(n.schema).lower(), str(name).lower())
                if key in seen:
                    self.err("E217", f"constraint name {name} is already used in schema {n.schema} "
                                     f"by {seen[key]}", doc, ptr, n.uid)
                else:
                    seen[key] = n.uid

    def check_relations(self, objs):
        seen = {}
        for n in self.entities:
            rk = self.mt.relation_key(objs[n.uid])
            if rk in seen:
                self.err("E201", f"{n.uid} has the same relation {rk} as {seen[rk]}",
                         n.doc, n.base + "/name", n.uid)
            else:
                seen[rk] = n.uid

    # -- conversion
    def to_node(self, n):
        mt = self.mt
        d = n.data
        cols = [mt.Column(
            name=c.name, type=c.ftype, nullable=c.nullable, default=c.vals.get("default"),
            identity=bool(c.vals.get("identity", False)), description=c.vals.get("description", ""),
            classification=c.vals.get("classification"), tags=list(c.vals.get("tags") or []),
            accepted_values=c.vals.get("accepted_values"), meta=dict(c.vals.get("meta") or {}),
            renamed_from=c.vals.get("renamed_from")) for c in n.cols]
        pk = None
        if n.pk:
            pk = mt.KeyConstraint(name=n.pk[0], columns=list(n.pk[1]), enforcement=n.pk[2])
        return mt.Node(
            unique_id=n.uid, resource_type="source" if n.is_source else "entity",
            package=n.doc.pkg, name=n.name, database=n.database, schema=n.schema,
            source_name=n.source_name, description=d.get("description", ""),
            subject_area=n.subject_area, tags=list(n.tags), owner=n.owner, meta=dict(n.meta),
            columns=cols, primary_key=pk,
            unique_keys=[mt.KeyConstraint(name=u[0], columns=list(u[1]), enforcement=u[2]) for u in n.uks],
            foreign_keys=[mt.ForeignKey(**f) for f in n.fks],
            checks=[mt.Check(name=c[0], expression=c[1], enforcement=c[2]) for c in n.checks],
            indexes=[mt.Index(name=i[0], columns=list(i[1]), unique=i[2]) for i in n.indexes],
            physical=dict(d.get("physical") or {}),
            grants=[mt.Grant(privilege=g["privilege"], to=list(g["to"])) for g in d.get("grants") or []],
            renamed_from=d.get("renamed_from"),
            original_file_path=n.doc.rel_path)

    # -- api
    def find_api(self, valid):
        pname = _g(self.project, "name")
        first = None
        for doc in valid:
            if "api" not in doc.data:
                continue
            if doc.pkg != pname:
                self.err("W411", f"the api section of package {doc.pkg} is ignored", doc, "/api",
                         severity="warning")
            elif first is None:
                first = doc
            else:
                self.err("E410", f"the project already has an api section in {first.rel_path}", doc, "/api")
        return first

    def compile_api(self, doc, manifest):
        ac = _load("api-compiler", "api_compiler", self.repo_root)
        res = ac.compile_api(doc.data["api"], manifest, _g(self.project, "name"), repo_root=self.repo_root)
        issues = _g(res, "issues") or []
        for iss in issues:
            self.err(_g(iss, "code"), _g(iss, "message"), doc, _g(iss, "pointer"))
        if issues:
            return None
        at = _load("api-types", "api_types", self.repo_root)
        manifest.api = at.api_to_dict(_g(res, "api"))
        return manifest


# ---------------------------------------------------------------- entry points

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    lf = _load("model-file-loader", "model_file_loader", repo_root)
    try:
        docs = lf.load_all(project, target=target, repo_root=repo_root)
    except lf.LoadError as e:
        pdir = os.path.realpath(_g(project, "project_dir"))
        path = os.path.relpath(os.path.realpath(os.path.join(pdir, e.path)), pdir).replace(os.sep, "/")
        return CompileResult(None, [Diagnostic("error", "E101", e.message, path, e.line)])
    return compile_documents(docs, project, target, repo_root=repo_root)
