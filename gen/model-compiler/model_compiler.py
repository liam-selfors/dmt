"""Model compiler: turns a project's RawDocuments into one validated Manifest."""
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlglot
from sqlglot import exp


# --------------------------------------------------------------------------
# Public data types
# --------------------------------------------------------------------------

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


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(modname, repo_root):
    slug = modname.replace("_", "-")
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root() or "", "gen", slug)
    path = os.path.join(base, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _fc(fc, key):
    v = _get(fc, "+" + key)
    return _get(fc, key) if v is None else v


def _coalesce(*vals):
    for v in vals:
        if v is not None:
            return v
    return None


# --------------------------------------------------------------------------
# Check expressions and defaults (R-COMP-015, R-COMP-016, R-COMP-023, R-COMP-025)
# --------------------------------------------------------------------------

_TSQL = {"sqlserver", "synapse", "fabric"}


def _parse_check(expression, adapter_type):
    reads = [] if adapter_type is None else ["tsql" if adapter_type in _TSQL else adapter_type]
    reads.append(None)
    for read in reads:
        try:
            return sqlglot.parse_one(expression, read=read)
        except Exception:
            continue
    return None


def _check_issue(expression, columns, adapter_type):
    tree = _parse_check(expression, adapter_type)
    if tree is None:
        return ("parse", None)
    known = {c.lower() for c in columns}
    for col in tree.find_all(exp.Column, bfs=False):
        if col.name.lower() not in known:
            return ("column", col.name)
    return None


def check_problem(expression, columns, adapter_type=None):
    issue = _check_issue(expression, columns, adapter_type)
    if issue is None:
        return None
    if issue[0] == "parse":
        return "it doesn't parse as SQL"
    return f"it names {issue[1]}, which isn't a column of the model"


_NUM = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_STR = re.compile(r"'(?:[^']|'')*'", re.S)
_KEYWORDS = {"true", "false", "null", "current_timestamp", "current_date"}
_DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_CANT = "it can't be scanned"


def _raw_problem(text):
    if not text.strip():
        return "it is empty"
    if "\n" in text or "\r" in text:
        return "it spans more than one line"
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "'":
            j = i + 1
            while True:
                if j >= n or text[j] == "\\":
                    return _CANT
                if text[j] == "'":
                    if text[j + 1:j + 2] == "'":
                        j += 2
                        continue
                    break
                j += 1
            i = j + 1
        elif c in "eE" and text[i + 1:i + 2] == "'" and not (
                i and (text[i - 1].isalnum() or text[i - 1] in "_$")):
            j = i + 2
            while True:
                if j >= n:
                    return _CANT
                ch = text[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "'":
                    if text[j + 1:j + 2] == "'":
                        j += 2
                        continue
                    break
                j += 1
            i = j + 1
        elif c == "$":
            m = _DOLLAR.match(text, i)
            if m is None:
                i += 1
                continue
            tag = m.group(0)
            end = text.find(tag, m.end())
            if end < 0:
                return _CANT
            i = end + len(tag)
        elif c in "\"`":
            j = i + 1
            while True:
                if j >= n:
                    return _CANT
                if text[j] == c:
                    if text[j + 1:j + 2] == c:
                        j += 2
                        continue
                    break
                j += 1
            i = j + 1
        elif c == ";":
            return "; outside a string literal"
        elif text.startswith("--", i):
            return "-- outside a string literal"
        elif text.startswith("/*", i):
            return "/* outside a string literal"
        else:
            i += 1
    return None


def default_problem(text, *, raw=False):
    if raw:
        return _raw_problem(text)
    if _NUM.fullmatch(text) or _STR.fullmatch(text) or text.lower() in _KEYWORDS:
        return None
    return "it isn't a literal, current_timestamp or current_date"


# --------------------------------------------------------------------------
# Refs
# --------------------------------------------------------------------------

_NM = r"([A-Za-z_][A-Za-z0-9_$]*)"
_REF1 = re.compile(r"ref\(\s*(['\"])" + _NM + r"\1\s*\)")
_REF2 = re.compile(r"ref\(\s*(['\"])" + _NM + r"\1\s*,\s*(['\"])" + _NM + r"\3\s*\)")
_SRC = re.compile(r"source\(\s*(['\"])" + _NM + r"\1\s*,\s*(['\"])" + _NM + r"\3\s*\)")
_REFS = [
    (_REF1, lambda pkg, m: f"entity.{pkg}.{m.group(2)}"),
    (_REF2, lambda pkg, m: f"entity.{m.group(2)}.{m.group(4)}"),
    (_SRC, lambda pkg, m: f"source.{pkg}.{m.group(2)}.{m.group(4)}"),
]

_DOMAIN_KEYS = ("type", "nullable", "description", "classification", "tags", "accepted_values")
_IDENTITY_TYPES = {"smallint", "integer", "bigint"}
_LEADING_ZERO = re.compile(r"[+-]?0\d")


# --------------------------------------------------------------------------
# Internal records
# --------------------------------------------------------------------------

class _Col:
    def __init__(self, name, raw, merged, doc, ptr, ltype, column, dom_checks):
        self.name = name
        self.raw = raw
        self.merged = merged
        self.doc = doc
        self.ptr = ptr
        self.ltype = ltype
        self.column = column
        self.dom_checks = dom_checks


class _Rec:
    def __init__(self, uid, name, pkg, doc, ptr, data, source=None, fc=None, enf=None):
        self.uid = uid
        self.name = name
        self.pkg = pkg
        self.doc = doc
        self.ptr = ptr
        self.data = data
        self.source = source
        self.fc = fc
        self.enf = enf
        self.cols = []
        self.col_by_l = {}
        self.pk = None
        self.pk_cols = []
        self.uk_objs = []
        self.keys = []
        self.cons = {k: [] for k in ("pk", "uk", "fk", "ck", "ix")}
        self.check_exist = True
        self.no_columns = False
        self.node = None


# --------------------------------------------------------------------------
# Compiler
# --------------------------------------------------------------------------

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.ms = _load("model_schema", repo_root)
        self.mfl = _load("model_file_loader", repo_root)
        self.pc = _load("project_config", repo_root)
        self.ts = _load("type_system", repo_root)
        self.mt = _load("manifest_types", repo_root)
        self.adapter = _get(target, "type")
        self.pkg_name = _get(project, "name")
        self.diags = []
        self.registry = {}
        self.domains = {}
        self.templates = {}
        self.entity_recs = []
        self.source_recs = []
        self.nodes = {}
        self.disabled = set()
        self.fc_cache = {}

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def rel(doc):
        return _get(_get(doc, "ref"), "rel_path")

    def line(self, doc, ptr):
        while True:
            ln = self.mfl.line_of(doc, ptr)
            if ln is not None or ptr == "":
                return ln
            ptr = ptr.rsplit("/", 1)[0]

    def diag(self, code, message, doc, ptr, node=None, severity="error"):
        self.diags.append(Diagnostic(severity, code, message, self.rel(doc),
                                     self.line(doc, ptr), node))

    def folder(self, pkg, rel_dir):
        key = (pkg, rel_dir)
        if key not in self.fc_cache:
            self.fc_cache[key] = self.pc.folder_config(self.project, pkg, rel_dir)
        return self.fc_cache[key]

    def claim(self, kind, uid, doc, ptr, node):
        k = uid.lower()
        first = self.registry.get(k)
        if first is not None:
            fdoc, fptr = first
            self.diag("E201", f"duplicate {kind} {uid}, first declared in "
                              f"{self.rel(fdoc)}:{self.line(fdoc, fptr)}", doc, ptr, node)
            return False
        self.registry[k] = (doc, ptr)
        return True

    @staticmethod
    def lookup(table, kind, text, pkg):
        p, _, n = text.rpartition(".")
        return table.get(f"{kind}.{p or pkg}.{n}".lower())

    def enforcement(self, rec, value):
        if value in (None, "auto") and rec.enf:
            return rec.enf
        return value or "auto"

    @staticmethod
    def spell(rec, raw):
        out = []
        for c in raw:
            col = rec.col_by_l.get(c.lower())
            out.append(c if col is None else col.name)
        return out

    def require(self, rec, raw, kind, cname, doc, ptr):
        if not rec.check_exist:
            return
        for c in raw:
            if c.lower() not in rec.col_by_l:
                self.diag("E211", f"{kind} {cname} of {rec.name} names {c}, which is not a "
                                  f"column of {rec.name}", doc, ptr, rec.uid)

    # -- phase A: registration -------------------------------------------

    def register(self, doc):
        ref = _get(doc, "ref")
        pkg = _get(ref, "package")
        data = _get(doc, "data")
        for i, d in enumerate(data.get("domains") or []):
            uid = f"domain.{pkg}.{d['name']}"
            ptr = f"/domains/{i}"
            if self.claim("domain", uid, doc, ptr, None):
                self.domains[uid.lower()] = (d, doc, ptr, pkg)
        for i, t in enumerate(data.get("templates") or []):
            uid = f"template.{pkg}.{t['name']}"
            ptr = f"/templates/{i}"
            if self.claim("template", uid, doc, ptr, None):
                self.templates[uid.lower()] = (t, doc, ptr, pkg)
        for i, s in enumerate(data.get("sources") or []):
            for j, t in enumerate(s.get("tables") or []):
                uid = f"source.{pkg}.{s['name']}.{t['name']}"
                ptr = f"/sources/{i}/tables/{j}"
                if self.claim("source table", uid, doc, ptr, uid):
                    rec = _Rec(uid, t["name"], pkg, doc, ptr, t, source=s)
                    self.source_recs.append(rec)
                    self.nodes[uid.lower()] = rec
        entities = data.get("entities") or []
        if not entities:
            return
        fc = self.folder(pkg, _get(ref, "rel_dir"))
        for i, e in enumerate(entities):
            uid = f"entity.{pkg}.{e['name']}"
            ptr = f"/entities/{i}"
            if not self.claim("entity", uid, doc, ptr, uid):
                continue
            if "enabled" in e:
                enabled = e["enabled"]
            else:
                fv = _fc(fc, "enabled")
                enabled = fv is None or bool(fv)
            if enabled:
                rec = _Rec(uid, e["name"], pkg, doc, ptr, e, fc=fc,
                           enf=_fc(fc, "enforcement") or None)
                self.entity_recs.append(rec)
                self.nodes[uid.lower()] = rec
            else:
                self.disabled.add(uid.lower())

    # -- columns ------------------------------------------------------------

    def compile_default(self, rec, cname, value, doc, ptr):
        if value is None:
            return None, False
        if isinstance(value, dict):
            text = value.get("sql")
            reason = default_problem(text, raw=True)
            if reason:
                self.diag("E215", f"column {cname} of {rec.name} has an unsafe raw default: "
                                  f"{reason}", doc, ptr, rec.uid)
                return None, False
            return text, True
        texts = _get(doc, "scalar_texts") or {}
        if isinstance(value, bool):
            src = texts.get(ptr)
            if src is not None and src.lower() not in ("true", "false"):
                self.diag("E215", f"column {cname} of {rec.name} has the default {src}, which "
                                  f"YAML reads as a boolean; quote it, or write true or false",
                          doc, ptr, rec.uid)
                return None, False
            text = "true" if value else "false"
        elif isinstance(value, (int, float)):
            src = texts.get(ptr)
            if src is None:
                src = str(value) if isinstance(value, int) else repr(value)
            text = src
            if _LEADING_ZERO.match(text):
                sign = text[0] if text[0] in "+-" else ""
                fixed = sign + re.sub(r"^0+(?=\d)", "", text[len(sign):])
                self.diag("E215", f"column {cname} of {rec.name} has the default {text}, whose "
                                  f"leading zero YAML may read as octal; write it without the "
                                  f"zero ({fixed}), or quote it on a text column",
                          doc, ptr, rec.uid)
                return None, False
        else:
            text = value
        reason = default_problem(text)
        if reason:
            self.diag("E215", f"column {cname} of {rec.name} has the default {text}: {reason}",
                      doc, ptr, rec.uid)
            return None, False
        return text, False

    def build_column(self, rec, entry):
        c, doc, ptr, pkg = entry
        name = c["name"]
        merged = dict(c)
        type_doc, type_ptr = doc, ptr + "/type"
        dom_checks = []
        if "domain" in c:
            found = self.lookup(self.domains, "domain", c["domain"], pkg)
            if found is None:
                self.diag("E203", f"unknown domain {c['domain']} on column {name} of {rec.name}",
                          doc, ptr + "/domain", rec.uid)
            else:
                d, ddoc, dptr, _ = found
                for key in _DOMAIN_KEYS:
                    if key not in c and key in d:
                        merged[key] = d[key]
                type_doc, type_ptr = ddoc, dptr + "/type"
                dom_checks = [x.replace("{column}", name) for x in d.get("checks") or []]
        text = merged.get("type")
        ltype = None
        ftext = text
        if text is not None:
            try:
                ltype = self.ts.parse_type(text)
                ftext = self.ts.format_type(ltype)
            except self.ts.TypeParseError as ex:
                self.diag("E205", str(ex), type_doc, type_ptr, rec.uid)
        default, default_sql = self.compile_default(rec, name, merged.get("default"), doc,
                                                    ptr + "/default")
        if merged.get("identity") and ltype is not None \
                and _get(ltype, "name") not in _IDENTITY_TYPES:
            self.diag("E213", f"column {name} of {rec.name} has identity: true, but its type "
                              f"{ftext} is not smallint, integer or bigint",
                      doc, ptr + "/identity", rec.uid)
        av = merged.get("accepted_values")
        column = self.mt.Column(
            name=name, type=ftext, nullable=merged.get("nullable") is not False,
            default=default, identity=bool(merged.get("identity", False)),
            description=merged.get("description", ""),
            classification=merged.get("classification"),
            tags=list(merged.get("tags") or []),
            accepted_values=None if av is None else list(av),
            meta=dict(merged.get("meta") or {}),
            renamed_from=merged.get("renamed_from"),
            default_sql=default_sql)
        return _Col(name, c, merged, doc, ptr, ltype, column, dom_checks)

    def build_columns(self, rec, entries):
        seen = set()
        for entry in entries:
            col = self.build_column(rec, entry)
            k = col.name.lower()
            if k in seen:
                self.diag("E202", f"duplicate column {col.name} in {rec.name}", col.doc, col.ptr,
                          rec.uid)
            else:
                seen.add(k)
                rec.col_by_l[k] = col
            rec.cols.append(col)

    # -- keys -------------------------------------------------------------

    def build_keys(self, rec, data, doc, ptr):
        mt = self.mt
        owner = rec.name
        pk = data.get("primary_key")
        long_form = isinstance(pk, dict)
        decl = (pk.get("columns") if long_form else pk) or []
        flags = [col.name for col in rec.cols if col.merged.get("primary_key") is True]
        pptr = ptr + "/primary_key"
        if decl and flags:
            self.diag("E214", f"{owner} declares its primary key both with primary_key and "
                              f"with column primary_key: true", doc, pptr, rec.uid)
        raw = decl or flags
        if raw:
            name = (pk.get("name") if long_form else None) or f"pk_{owner}"
            cols = self.spell(rec, raw)
            self.require(rec, raw, "primary key", name, doc, pptr)
            rec.pk_cols = cols
            rec.keys.append(cols)
            rec.pk = mt.KeyConstraint(
                name=name, columns=cols,
                enforcement=self.enforcement(rec, pk.get("enforcement") if long_form else None))
            rec.cons["pk"].append((name, doc, pptr))
            for c in cols:
                col = rec.col_by_l.get(c.lower())
                if col is not None:
                    if col.raw.get("nullable") is True:
                        self.diag("E212", f"column {col.name} of {owner} is in the primary key "
                                          f"{name} but is declared nullable: true",
                                  col.doc, col.ptr + "/nullable", rec.uid)
                    col.column.nullable = False
        for k, uk in enumerate(data.get("unique_keys") or []):
            raw = uk["columns"]
            cols = self.spell(rec, raw)
            name = uk.get("name") or "_".join(["uq", owner] + cols)
            uptr = f"{ptr}/unique_keys/{k}"
            self.require(rec, raw, "unique key", name, doc, uptr)
            self.add_unique(rec, name, cols, uk.get("enforcement"), doc, uptr)
        for col in rec.cols:
            if col.merged.get("unique") is True:
                self.add_unique(rec, f"uq_{owner}_{col.name}", [col.name], None, col.doc,
                                col.ptr + "/unique")

    def add_unique(self, rec, name, cols, enf, doc, ptr):
        rec.uk_objs.append(self.mt.KeyConstraint(name=name, columns=cols,
                                                 enforcement=self.enforcement(rec, enf)))
        rec.keys.append(cols)
        rec.cons["uk"].append((name, doc, ptr))

    # -- checks and indexes -------------------------------------------------

    def add_check(self, rec, out, name, expression, enf, doc, ptr):
        issue = _check_issue(expression, [c.name for c in rec.cols], self.adapter)
        if issue is not None:
            if issue[0] == "parse":
                self.diag("E216", f"check {name} of {rec.name} is not valid SQL: {expression}",
                          doc, ptr, rec.uid)
            else:
                self.diag("E211", f"check {name} of {rec.name} names {issue[1]}, which is not "
                                  f"a column of {rec.name}", doc, ptr, rec.uid)
        out.append(self.mt.Check(name=name, expression=expression,
                                 enforcement=self.enforcement(rec, enf)))
        rec.cons["ck"].append((name, doc, ptr))

    def build_checks(self, rec, data, doc, ptr):
        out = []
        n = 0
        for k, ck in enumerate(data.get("checks") or []):
            name = ck.get("name")
            if name is None:
                n += 1
                name = f"ck_{rec.name}_{n}"
            self.add_check(rec, out, name, ck["expression"], ck.get("enforcement"), doc,
                           f"{ptr}/checks/{k}")
        for col in rec.cols:
            for m, expression in enumerate(col.dom_checks, 1):
                self.add_check(rec, out, f"ck_{rec.name}_{col.name}_{m}", expression, None,
                               col.doc, col.ptr + "/domain")
        return out

    def build_indexes(self, rec, data, doc, ptr):
        out = []
        for k, ix in enumerate(data.get("indexes") or []):
            raw = ix["columns"]
            cols = self.spell(rec, raw)
            name = ix.get("name") or "_".join(["ix", rec.name] + cols)
            iptr = f"{ptr}/indexes/{k}"
            self.require(rec, raw, "index", name, doc, iptr)
            unique = bool(ix.get("unique", False))
            pg = ix.get("postgres")
            postgres = None
            if pg is not None:
                method = (pg.get("method") or "btree").lower()
                opclass = pg.get("opclass")
                opclass = [None] * len(cols) if opclass is None else list(opclass)
                postgres = {"method": method, "opclass": opclass}
                if unique and method != "btree":
                    self.diag("E220", f"index {name} of {rec.name} is unique, which PostgreSQL "
                                      f"allows only with method btree",
                              doc, iptr + "/postgres/method", rec.uid)
                if len(opclass) != len(cols):
                    self.diag("E221", f"index {name} of {rec.name} has {len(opclass)} operator "
                                      f"class(es) for {len(cols)} column(s)",
                              doc, iptr + "/postgres/opclass", rec.uid)
            out.append(self.mt.Index(name=name, columns=cols, unique=unique, postgres=postgres))
            rec.cons["ix"].append((name, doc, iptr))
        return out

    # -- phase B: nodes -----------------------------------------------------

    def build_source(self, rec):
        t, s, doc, ptr = rec.data, rec.source, rec.doc, rec.ptr
        entries = [(c, doc, f"{ptr}/columns/{j}", rec.pkg)
                   for j, c in enumerate(t.get("columns") or [])]
        rec.no_columns = not entries
        rec.check_exist = bool(entries)
        self.build_columns(rec, entries)
        self.build_keys(rec, t, doc, ptr)
        rec.node = self.mt.Node(
            unique_id=rec.uid, resource_type="source", package=rec.pkg, name=rec.name,
            database=s.get("database"), schema=s["schema"], source_name=s["name"],
            description=t.get("description", ""),
            columns=[c.column for c in rec.cols], primary_key=rec.pk,
            unique_keys=rec.uk_objs, original_file_path=self.rel(doc))

    def build_entity(self, rec):
        e, doc, ptr, fc = rec.data, rec.doc, rec.ptr, rec.fc
        own = e.get("columns") or []
        entries = [(c, doc, f"{ptr}/columns/{j}", rec.pkg) for j, c in enumerate(own)]
        names = {c["name"].lower() for c in own}
        for k, tname in enumerate(e.get("templates") or []):
            tptr_e = f"{ptr}/templates/{k}"
            found = self.lookup(self.templates, "template", tname, rec.pkg)
            if found is None:
                self.diag("E204", f"unknown template {tname} in {rec.name}", doc, tptr_e, rec.uid)
                continue
            t, tdoc, tptr, tpkg = found
            for j, tc in enumerate(t["columns"]):
                if tc["name"].lower() in names:
                    self.diag("E218", f"template {tname} adds column {tc['name']}, which "
                                      f"{rec.name} already has", doc, tptr_e, rec.uid)
                    continue
                names.add(tc["name"].lower())
                entries.append((tc, tdoc, f"{tptr}/columns/{j}", tpkg))
        self.build_columns(rec, entries)
        self.build_keys(rec, e, doc, ptr)
        indexes = self.build_indexes(rec, e, doc, ptr)
        checks = self.build_checks(rec, e, doc, ptr)
        pdefaults = _get(self.project, "defaults")
        schema = (e.get("schema") or _fc(fc, "schema") or _get(pdefaults, "schema")
                  or _get(self.target, "schema"))
        tags = []
        for tag in list(_fc(fc, "tags") or []) + list(e.get("tags") or []):
            if tag not in tags:
                tags.append(tag)
        meta = dict(_fc(fc, "meta") or {})
        meta.update(e.get("meta") or {})
        rec.node = self.mt.Node(
            unique_id=rec.uid, resource_type="entity", package=rec.pkg, name=rec.name,
            database=None, schema=schema, source_name=None,
            description=e.get("description", ""),
            subject_area=_coalesce(e.get("subject_area"), _fc(fc, "subject_area")),
            tags=tags, owner=_coalesce(e.get("owner"), _fc(fc, "owner")), meta=meta,
            columns=[c.column for c in rec.cols], primary_key=rec.pk,
            unique_keys=rec.uk_objs, foreign_keys=[], checks=checks, indexes=indexes,
            physical=dict(e.get("physical") or {}),
            grants=[self.mt.Grant(privilege=g["privilege"], to=list(g["to"]))
                    for g in e.get("grants") or []],
            renamed_from=e.get("renamed_from"), original_file_path=self.rel(doc))

    # -- phase C: foreign keys ------------------------------------------------

    def resolve_ref(self, rec, text, doc, ptr):
        stripped = text.strip()
        for rx, fmt in _REFS:
            m = rx.fullmatch(stripped)
            if m:
                uid = fmt(rec.pkg, m)
                target = self.nodes.get(uid.lower())
                if target is not None:
                    return target
                if uid.lower() in self.disabled:
                    self.diag("E207", f"reference {text} names the disabled entity {uid}",
                              doc, ptr, rec.uid)
                    return None
                break
        self.diag("E206", f"unresolved reference {text}", doc, ptr, rec.uid)
        return None

    def build_fks(self, rec):
        mt = self.mt
        items = []
        for k, fk in enumerate(rec.data.get("foreign_keys") or []):
            fptr = f"{rec.ptr}/foreign_keys/{k}"
            items.append((fk, fk["columns"], fk["references"], rec.doc, fptr,
                          fptr + "/references", False))
        for col in rec.cols:
            r = col.raw.get("references")
            if r is not None:
                rptr = col.ptr + "/references"
                items.append(({}, [col.name], r, col.doc, rptr, rptr, True))
        counts = {}
        out = []
        for fk, raw_cols, ref_text, doc, ptr, ref_ptr, short in items:
            target = self.resolve_ref(rec, ref_text, doc, ref_ptr)
            if target is None:
                continue
            if short and len(target.pk_cols) != 1:
                self.diag("E219", f"column {raw_cols[0]} of {rec.name} references {target.uid}, "
                                  f"whose primary key is not exactly one column",
                          doc, ptr, rec.uid)
                continue
            tk = target.uid.lower()
            n = counts[tk] = counts.get(tk, 0) + 1
            name = fk.get("name") or (f"fk_{rec.name}_{target.name}"
                                      + (f"_{n}" if n > 1 else ""))
            cols = self.spell(rec, raw_cols)
            self.require(rec, raw_cols, "foreign key", name, doc, ptr)
            rc = fk.get("referenced_columns")
            ok = True
            if target.no_columns and rc is None:
                self.diag("E208", f"foreign key {name} of {rec.name} references {target.uid}, "
                                  f"which declares no columns, so referenced_columns must be "
                                  f"given", doc, ptr, rec.uid)
                ref_cols = []
                ok = False
            else:
                ref_raw = target.pk_cols if rc is None else rc
                ref_cols = list(ref_raw)
                if not target.no_columns:
                    want = [c.lower() for c in ref_raw]
                    match = next((key for key in target.keys
                                  if [c.lower() for c in key] == want), None)
                    if match is None:
                        self.diag("E208", f"foreign key {name} of {rec.name} references "
                                          f"({', '.join(ref_raw)}) of {target.uid}, which is not "
                                          f"its primary key or one of its unique keys",
                                  doc, ptr, rec.uid)
                        ok = False
                    else:
                        ref_cols = list(match)
                if len(cols) != len(ref_raw):
                    self.diag("E209", f"foreign key {name} of {rec.name} has {len(cols)} "
                                      f"column(s) but {len(ref_raw)} referenced column(s)",
                              doc, ptr, rec.uid)
                    ok = False
            if ok and not target.no_columns:
                for cc, pc in zip(cols, ref_cols):
                    ccol = rec.col_by_l.get(cc.lower())
                    pcol = target.col_by_l.get(pc.lower())
                    if ccol is not None and pcol is not None and ccol.ltype is not None \
                            and pcol.ltype is not None \
                            and not self.ts.fk_compatible(ccol.ltype, pcol.ltype):
                        self.diag("E210", f"foreign key {name} of {rec.name}: column {ccol.name} "
                                          f"({ccol.column.type}) is not compatible with "
                                          f"{target.name}.{pcol.name} ({pcol.column.type})",
                                  doc, ptr, rec.uid)
            cset = {c.lower() for c in cols}
            cardinality = fk.get("cardinality") or (
                "one_to_one" if any({c.lower() for c in key} == cset for key in rec.keys)
                else "many_to_one")
            optional = _coalesce(fk.get("optional"), any(
                rec.col_by_l[c.lower()].column.nullable for c in cols
                if c.lower() in rec.col_by_l))
            out.append(mt.ForeignKey(
                name=name, columns=cols, ref_unique_id=target.uid, referenced_columns=ref_cols,
                on_delete=fk.get("on_delete") or "no_action",
                on_update=fk.get("on_update") or "no_action",
                cardinality=cardinality, optional=optional,
                enforcement=self.enforcement(rec, fk.get("enforcement"))))
            rec.cons["fk"].append((name, doc, ptr))
        rec.node.foreign_keys = out

    # -- phase D: names -----------------------------------------------------

    def check_names(self):
        pg = self.adapter == "postgres"
        schema_sets = {}
        for rec in self.entity_recs:
            sset = schema_sets.setdefault(rec.node.schema.lower(), {})
            eset = {}
            for kind in ("pk", "uk", "fk", "ck", "ix"):
                if pg:
                    sets = ([sset] if kind in ("pk", "uk", "ix") else []) + \
                           ([eset] if kind != "ix" else [])
                else:
                    sets = [sset]
                for name, doc, ptr in rec.cons[kind]:
                    k = name.lower()
                    first = next((s[k] for s in sets if k in s), None)
                    if first is not None:
                        self.diag("E217", f"constraint name {name} of {rec.name} is already "
                                          f"used in schema {rec.node.schema} by {first}",
                                  doc, ptr, rec.uid)
                    else:
                        for s in sets:
                            s[k] = rec.name

    def check_relation_keys(self):
        seen = {}
        for rec in self.entity_recs:
            k = self.mt.relation_key(rec.node)
            first = seen.get(k)
            if first is not None:
                self.diag("E201", f"duplicate entity {rec.uid}, first declared in "
                                  f"{self.rel(first.doc)}:{self.line(first.doc, first.ptr)}",
                          rec.doc, rec.ptr, rec.uid)
            else:
                seen[k] = rec

    # -- manifest and api -----------------------------------------------------

    def manifest(self):
        recs = sorted(self.entity_recs + self.source_recs, key=lambda r: r.uid)
        pdefaults = _get(self.project, "defaults")
        ext = _get(_get(self.project, "postgres"), "extensions") or []
        return self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=self.pkg_name,
            target_name=_get(self.target, "target_name"),
            adapter_type=self.adapter,
            defaults={"enforcement": _get(pdefaults, "enforcement"),
                      "strict_constraints": _get(pdefaults, "strict_constraints"),
                      "constraint_validation": _get(pdefaults, "constraint_validation")},
            nodes={r.uid: r.node for r in recs},
            api=None,
            platform={"postgres": {"extensions": list(ext)}} if ext else None)

    def has_error(self):
        return any(d.severity == "error" for d in self.diags)

    def compile_api(self, valid, manifest):
        first = None
        for doc in valid:
            data = _get(doc, "data")
            if "api" not in data:
                continue
            pkg = _get(_get(doc, "ref"), "package")
            if pkg != self.pkg_name:
                self.diag("W411", f"the api section of package {pkg} is ignored", doc, "/api",
                          None, severity="warning")
            elif first is None:
                first = doc
            else:
                self.diag("E410", f"the project already has an api section in "
                                  f"{self.rel(first)}", doc, "/api", None)
        if first is None or self.has_error():
            return
        ac = _load("api_compiler", self.repo_root)
        at = _load("api_types", self.repo_root)
        res = ac.compile_api(_get(first, "data")["api"], manifest, self.pkg_name,
                             repo_root=self.repo_root)
        issues = list(_get(res, "issues") or [])
        for iss in issues:
            self.diag(_get(iss, "code"), _get(iss, "message"), first, _get(iss, "pointer"), None)
        if not issues:
            manifest.api = at.api_to_dict(_get(res, "api"))

    # -- driver -----------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = self.ms.validate(_get(doc, "data"))
            for iss in issues:
                self.diag("E102", _get(iss, "message"), doc, _get(iss, "pointer"))
            if not issues:
                valid.append(doc)
        for doc in valid:
            self.register(doc)
        for rec in self.source_recs:
            self.build_source(rec)
        for rec in self.entity_recs:
            self.build_entity(rec)
        for rec in self.entity_recs:
            self.build_fks(rec)
        self.check_names()
        self.check_relation_keys()
        manifest = self.manifest()
        self.compile_api(valid, manifest)
        self.diags.sort(key=lambda d: (d.path or "", d.line or 0, d.code))
        return CompileResult(None if self.has_error() else manifest, self.diags)


# --------------------------------------------------------------------------
# Public functions
# --------------------------------------------------------------------------

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    mfl = _load("model_file_loader", repo_root)
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as ex:
        path = _get(ex, "path")
        if path is not None and os.path.isabs(path):
            path = os.path.relpath(path, _get(project, "project_dir")).replace(os.sep, "/")
        return CompileResult(None, [Diagnostic("error", "E101", _get(ex, "message"), path,
                                               _get(ex, "line"), None)])
    return compile_documents(docs, project, target, repo_root=repo_root)
