"""Model compiler (comp-model-compiler).

Turns a project's RawDocuments into one validated Manifest: folder config
and defaults, domains, templates and column shorthands expanded, every ref
and source resolved to a unique id, types canonicalized, and every key,
foreign key, check and name checked.  Each problem is reported as a
Diagnostic at its file and line.
"""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

__all__ = ["Diagnostic", "CompileResult", "compile_project", "compile_documents"]


# ---------------------------------------------------------------------------
# helpers

def _g(obj, key, default=None):
    """Dual dict-or-attribute access."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _fcv(fc, key):
    """A folder config value, whether keyed with or without the '+'."""
    v = _g(fc, key)
    if v is not None:
        return v
    return _g(fc, "+" + key)


def _enf(value, folder):
    if (value is None or value == "auto") and folder:
        return folder
    return value or "auto"


# ---------------------------------------------------------------------------
# dependency loading

_SLUGS = {
    "model_schema": "model-schema",
    "model_file_loader": "model-file-loader",
    "project_config": "project-config",
    "type_system": "type-system",
    "manifest_types": "manifest-types",
    "api_compiler": "api-compiler",
    "api_types": "api-types",
}


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(name, repo_root):
    slug = _SLUGS[name]
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    mod = sys.modules.get(name)
    existing = getattr(mod, "__file__", None)
    if existing and os.path.realpath(existing) == path:
        return mod
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _Deps:
    def __init__(self, repo_root):
        self.repo_root = repo_root
        self.cache = {}

    def get(self, name):
        mod = self.cache.get(name)
        if mod is None:
            mod = _load(name, self.repo_root)
            self.cache[name] = mod
        return mod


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
# refs, defaults, raw SQL scanning

_ARG = r"""\s*(?:'([^'"]*)'|"([^'"]*)")\s*"""
_REF_RE = re.compile(r"\s*(ref|source)\s*\((.*)\)\s*", re.S)
_ONE_RE = re.compile(_ARG, re.S)
_TWO_RE = re.compile(_ARG + "," + _ARG, re.S)


def _pick(a, b):
    return a if a is not None else b


def _parse_ref(text):
    m = _REF_RE.fullmatch(text)
    if m is None:
        return None
    kind, inner = m.group(1), m.group(2)
    two = _TWO_RE.fullmatch(inner)
    if two is not None:
        return kind, [_pick(two.group(1), two.group(2)),
                      _pick(two.group(3), two.group(4))]
    one = _ONE_RE.fullmatch(inner)
    if one is not None and kind == "ref":
        return kind, [_pick(one.group(1), one.group(2))]
    return None


_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_STRING_RE = re.compile(r"'(?:[^']|'')*'", re.S)
_KEYWORDS = {"true", "false", "null", "current_timestamp", "current_date"}
_LEADING_ZERO_RE = re.compile(r"[+-]?0\d")
_INT_TYPES = ("smallint", "integer", "bigint")
_DOMAIN_KEYS = ("type", "nullable", "description", "classification", "tags",
                "accepted_values")
_DOLLAR_RE = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*)?\$")
_UNSCANNABLE = "it can't be scanned"


def _is_literal(text):
    return (_NUMBER_RE.fullmatch(text) is not None
            or _STRING_RE.fullmatch(text) is not None
            or text.lower() in _KEYWORDS)


def _strip_zeros(text):
    sign = text[0] if text[0] in "+-" else ""
    rest = text[len(sign):].lstrip("0")
    if not rest or not rest[0].isdigit():
        rest = "0" + rest
    return sign + rest


def _close(s, j, q, mode):
    """Index of the closing quote q from j, or -1. mode: 'esc', 'bad' or None."""
    n = len(s)
    while j < n:
        ch = s[j]
        if ch == "\\" and mode:
            if mode == "bad":
                return -1
            j += 2
            continue
        if ch == q:
            if s.startswith(q, j + 1):
                j += 2
                continue
            return j
        j += 1
    return -1


def _scan(s):
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in "eE" and s.startswith("'", i + 1):
            k = _close(s, i + 2, "'", "esc")
        elif c == "'":
            k = _close(s, i + 1, "'", "bad")
        elif c in "\"`":
            k = _close(s, i + 1, c, None)
        elif c == "$":
            m = _DOLLAR_RE.match(s, i)
            if m is None:
                i += 1
                continue
            tag = m.group(0)
            k = s.find(tag, m.end())
            if k < 0:
                return _UNSCANNABLE
            i = k + len(tag)
            continue
        elif c == ";":
            return "; outside a string literal"
        elif s.startswith("--", i):
            return "-- outside a string literal"
        elif s.startswith("/*", i):
            return "/* outside a string literal"
        else:
            i += 1
            continue
        if k < 0:
            return _UNSCANNABLE
        i = k + 1
    return None


def _unsafe(text):
    if not text.strip():
        return "it is empty"
    if "\n" in text or "\r" in text:
        return "it spans more than one line"
    return _scan(text)


# ---------------------------------------------------------------------------
# internal records

class _Doc:
    __slots__ = ("raw", "package", "rel_path", "rel_dir", "data", "texts")

    def __init__(self, raw):
        ref = _g(raw, "ref")
        self.raw = raw
        self.package = _g(ref, "package")
        self.rel_path = _g(ref, "rel_path")
        self.rel_dir = _g(ref, "rel_dir")
        self.data = _g(raw, "data")
        self.texts = _g(raw, "scalar_texts") or {}


class _Decl:
    __slots__ = ("uid", "decl", "doc", "ptr", "src", "enabled", "fc")

    def __init__(self, uid, decl, doc, ptr, src):
        self.uid = uid
        self.decl = decl
        self.doc = doc
        self.ptr = ptr
        self.src = src
        self.enabled = True
        self.fc = None


class _Col:
    __slots__ = ("raw", "m", "doc", "ptr", "name", "lt", "text", "default",
                 "default_sql", "identity", "dchecks", "nullable")


class _Info:
    __slots__ = ("decl", "uid", "name", "doc", "ptr", "cols", "lookup",
                 "lenient", "keys", "key_sets", "cons", "fks", "schema",
                 "node", "fenf")


# ---------------------------------------------------------------------------
# the compiler

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.deps = _Deps(repo_root)
        self.mfl = self.deps.get("model_file_loader")
        self.ms = self.deps.get("model_schema")
        self.pc = self.deps.get("project_config")
        self.ts = self.deps.get("type_system")
        self.mt = self.deps.get("manifest_types")
        self.pname = _g(project, "name")
        self.defaults = _g(project, "defaults")
        self.diags = []
        self.entities = {}
        self.domains = {}
        self.templates = {}
        self.sources = {}
        self.infos = {}
        self.types = {}
        self.sql = {}
        self.fcs = {}

    # -- diagnostics -------------------------------------------------------
    def _line(self, doc, ptr):
        while True:
            ln = self.mfl.line_of(doc.raw, ptr)
            if ln is not None or ptr == "":
                return ln
            ptr = ptr[:ptr.rfind("/")]

    def _err(self, code, msg, doc, ptr, node, severity="error"):
        self.diags.append(Diagnostic(severity, code, msg, doc.rel_path,
                                     self._line(doc, ptr), node))

    # -- run ---------------------------------------------------------------
    def run(self, docs):
        valid = []
        for raw in docs:
            doc = _Doc(raw)
            issues = self.ms.validate(doc.data)
            for iss in issues:
                self.diags.append(Diagnostic(
                    "error", "E102", _g(iss, "message"), doc.rel_path,
                    self.mfl.line_of(raw, _g(iss, "pointer")), None))
            if not issues:
                valid.append(doc)

        for doc in valid:
            self._register(doc)

        for d in self.entities.values():
            d.fc = self._fc(d.doc)
            en = d.decl.get("enabled")
            if en is None:
                fe = _fcv(d.fc, "enabled")
                en = True if fe is None else bool(fe)
            d.enabled = en

        ent_infos = [self._build(d, False) for d in self.entities.values()
                     if d.enabled]
        src_infos = [self._build(d, True) for d in self.sources.values()]
        self._relation_keys(ent_infos)
        for info in ent_infos:
            self._foreign_keys(info)
        self._names(ent_infos)
        api_doc = self._api_doc(valid)

        manifest = None
        if not self._has_error():
            manifest = self._manifest(ent_infos + src_infos)
            if api_doc is not None:
                manifest = self._api(api_doc, manifest)

        diags = sorted(self.diags, key=lambda d: (
            d.path or "", d.line if d.line is not None else 0, d.code))
        result = CompileResult(manifest, diags)
        if not result.ok:
            result.manifest = None
        return result

    def _has_error(self):
        return any(d.severity == "error" for d in self.diags)

    # -- registration ------------------------------------------------------
    def _register(self, doc):
        pkg = doc.package
        data = doc.data
        for i, e in enumerate(data.get("domains") or []):
            self._decl(self.domains, "domain", f"{pkg}.{e['name']}", e, doc,
                       f"/domains/{i}", False)
        for i, e in enumerate(data.get("templates") or []):
            self._decl(self.templates, "template", f"{pkg}.{e['name']}", e,
                       doc, f"/templates/{i}", False)
        for i, e in enumerate(data.get("entities") or []):
            self._decl(self.entities, "entity", f"entity.{pkg}.{e['name']}",
                       e, doc, f"/entities/{i}", True)
        for i, s in enumerate(data.get("sources") or []):
            for j, t in enumerate(s.get("tables") or []):
                self._decl(self.sources, "source table",
                           f"source.{pkg}.{s['name']}.{t['name']}", t, doc,
                           f"/sources/{i}/tables/{j}", True, s)

    def _decl(self, reg, kind, uid, decl, doc, ptr, is_node, src=None):
        key = uid.lower()
        first = reg.get(key)
        if first is not None:
            self._err("E201",
                      f"duplicate {kind} {uid}, first declared in "
                      f"{first.doc.rel_path}:{self._line(first.doc, first.ptr)}",
                      doc, ptr, uid if is_node else None)
            return
        reg[key] = _Decl(uid, decl, doc, ptr, src)

    def _lookup(self, reg, ref, pkg):
        p, _, n = ref.rpartition(".")
        if not p:
            p = pkg
        return reg.get(f"{p}.{n}".lower())

    def _fc(self, doc):
        key = (doc.package, doc.rel_dir)
        if key not in self.fcs:
            self.fcs[key] = self.pc.folder_config(self.project, doc.package,
                                                  doc.rel_dir)
        return self.fcs[key]

    # -- columns -----------------------------------------------------------
    def _type(self, text):
        r = self.types.get(text)
        if r is None:
            try:
                lt = self.ts.parse_type(text)
                r = (lt, self.ts.format_type(lt))
            except self.ts.TypeParseError as ex:
                r = str(ex)
            self.types[text] = r
        return r

    def _default(self, c, cdoc, cptr, ename, uid):
        v = c.get("default")
        if v is None:
            return None, False
        dp = cptr + "/default"
        cname = c["name"]
        if isinstance(v, dict):
            text = v.get("sql")
            reason = _unsafe(text)
            if reason:
                self._err("E215", f"column {cname} of {ename} has an unsafe "
                          f"raw default: {reason}", cdoc, dp, uid)
                return None, False
            return text, True
        if isinstance(v, bool):
            src = cdoc.texts.get(dp)
            if src is not None and src.lower() not in ("true", "false"):
                self._err("E215", f"column {cname} of {ename} has the default "
                          f"{src}, which YAML reads as a boolean; quote it, or "
                          f"write true or false", cdoc, dp, uid)
                return None, False
            text = "true" if v else "false"
        elif isinstance(v, (int, float)):
            text = cdoc.texts.get(dp)
            if text is None:
                text = str(v) if isinstance(v, int) else repr(v)
            if _LEADING_ZERO_RE.match(text):
                self._err("E215", f"column {cname} of {ename} has the default "
                          f"{text}, whose leading zero YAML may read as octal; "
                          f"write it without the zero ({_strip_zeros(text)}), "
                          f"or quote it on a text column", cdoc, dp, uid)
                return None, False
        else:
            text = v
        if not _is_literal(text):
            self._err("E215", f"column {cname} of {ename} has the default "
                      f"{text}, which is not a SQL literal, current_timestamp "
                      f"or current_date", cdoc, dp, uid)
            return None, False
        return text, False

    def _column(self, c, cdoc, cptr, ename, uid):
        ci = _Col()
        ci.raw = c
        ci.doc = cdoc
        ci.ptr = cptr
        ci.name = c["name"]
        ci.dchecks = []
        m = dict(c)
        tdoc, tptr = cdoc, cptr + "/type"
        dname = c.get("domain")
        if dname is not None:
            dd = self._lookup(self.domains, dname, cdoc.package)
            if dd is None:
                self._err("E203", f"unknown domain {dname}", cdoc,
                          cptr + "/domain", uid)
            else:
                for k in _DOMAIN_KEYS:
                    if k not in c and k in dd.decl:
                        m[k] = dd.decl[k]
                tdoc, tptr = dd.doc, dd.ptr + "/type"
                ci.dchecks = list(dd.decl.get("checks") or [])
        ci.m = m
        ci.lt = None
        ci.text = None
        if "type" in m:
            r = self._type(m["type"])
            if isinstance(r, str):
                self._err("E205", r, tdoc, tptr, uid)
            else:
                ci.lt, ci.text = r
        ci.default, ci.default_sql = self._default(c, cdoc, cptr, ename, uid)
        ci.identity = c.get("identity") is True
        if ci.identity and ci.lt is not None and _g(ci.lt, "name") not in _INT_TYPES:
            self._err("E213", f"column {ci.name} of {ename} is an identity "
                      f"column of type {ci.text}; identity needs smallint, "
                      f"integer or bigint", cdoc, cptr + "/identity", uid)
        nullable = m.get("nullable")
        ci.nullable = True if nullable is None else nullable
        return ci

    def _mcol(self, ci):
        m = ci.m
        av = m.get("accepted_values")
        return self.mt.Column(
            name=ci.name, type=ci.text, nullable=ci.nullable,
            default=ci.default, identity=ci.identity,
            description=m.get("description", ""),
            classification=m.get("classification"),
            tags=list(m.get("tags") or []),
            accepted_values=None if av is None else list(av),
            meta=dict(m.get("meta") or {}),
            renamed_from=m.get("renamed_from"),
            default_sql=ci.default_sql)

    # -- constraint columns ------------------------------------------------
    def _cols(self, info, items):
        out, missing = [], []
        for w, p in items:
            ci = info.lookup.get(w.lower())
            out.append(w if ci is None else ci.name)
            if ci is None and not info.lenient:
                missing.append((w, p))
        return out, missing

    def _missing(self, info, missing, kind, cname):
        for w, p in missing:
            self._err("E211", f"{kind} {cname} of {info.name} names the column "
                      f"{w}, which {info.name} does not have", info.doc, p,
                      info.uid)

    def _sql_cols(self, expr):
        if expr not in self.sql:
            try:
                tree = sqlglot.parse_one(expr)
                r = list(dict.fromkeys(c.name for c in tree.find_all(exp.Column)))
            except SqlglotError:
                r = None
            self.sql[expr] = r
        return self.sql[expr]

    def _check(self, info, cname, expr, cdoc, cptr):
        cols = self._sql_cols(expr)
        if cols is None:
            self._err("E216", f"check {cname} of {info.name} is not valid SQL: "
                      f"{expr}", cdoc, cptr, info.uid)
            return
        for c in cols:
            if c.lower() not in info.lookup:
                self._err("E211", f"check {cname} of {info.name} names the "
                          f"column {c}, which {info.name} does not have",
                          cdoc, cptr, info.uid)

    # -- nodes -------------------------------------------------------------
    def _build(self, d, is_source):
        mt = self.mt
        raw, doc, ptr, uid = d.decl, d.doc, d.ptr, d.uid
        name = raw["name"]
        info = _Info()
        info.decl, info.uid, info.name, info.doc, info.ptr = d, uid, name, doc, ptr
        info.cons = []
        info.fks = []
        fenf = None if is_source else (_fcv(d.fc, "enforcement") or None)
        info.fenf = fenf

        items = [(c, doc, f"{ptr}/columns/{j}")
                 for j, c in enumerate(raw.get("columns") or [])]
        if not is_source:
            existing = {c["name"].lower() for c, _, _ in items}
            for k, tname in enumerate(raw.get("templates") or []):
                t = self._lookup(self.templates, tname, doc.package)
                if t is None:
                    self._err("E204", f"unknown template {tname}", doc,
                              f"{ptr}/templates/{k}", uid)
                    continue
                for j, c in enumerate(t.decl.get("columns") or []):
                    low = c["name"].lower()
                    if low in existing:
                        self._err("E218", f"template {tname} of {name} adds the "
                                  f"column {c['name']}, which {name} already has",
                                  doc, f"{ptr}/templates/{k}", uid)
                    existing.add(low)
                    items.append((c, t.doc, f"{t.ptr}/columns/{j}"))
        info.lenient = is_source and not items

        cols, lookup = [], {}
        for c, cdoc, cptr in items:
            ci = self._column(c, cdoc, cptr, name, uid)
            low = ci.name.lower()
            if low in lookup:
                self._err("E202", f"column {ci.name} of {name} is declared more "
                          f"than once", cdoc, cptr, uid)
            else:
                lookup[low] = ci
            cols.append(ci)
        info.cols, info.lookup = cols, lookup

        # primary key
        pk = None
        keys = []
        epk = raw.get("primary_key")
        flags = [ci for ci in cols if ci.raw.get("primary_key") is True]
        pk_items, pk_name, pk_enf = None, None, None
        if epk:
            if isinstance(epk, dict):
                written, base = epk["columns"], f"{ptr}/primary_key/columns"
                pk_name, pk_enf = epk.get("name"), epk.get("enforcement")
            else:
                written, base = epk, f"{ptr}/primary_key"
            pk_items = [(c, f"{base}/{q}") for q, c in enumerate(written)]
            if flags:
                self._err("E214", f"the primary key of {name} is declared both "
                          f"on the entity and on its columns "
                          f"{', '.join(ci.name for ci in flags)}",
                          doc, f"{ptr}/primary_key", uid)
        elif flags:
            pk_items = [(ci.name, ci.ptr + "/primary_key") for ci in flags]
        if pk_items is not None:
            pk_name = pk_name or f"pk_{name}"
            pk_cols, miss = self._cols(info, pk_items)
            self._missing(info, miss, "primary key", pk_name)
            for c in pk_cols:
                ci = lookup.get(c.lower())
                if ci is not None:
                    if ci.raw.get("nullable") is True:
                        self._err("E212", f"column {ci.name} of {name} is in the "
                                  f"primary key {pk_name} but is declared "
                                  f"nullable: true", ci.doc,
                                  ci.ptr + "/nullable", uid)
                    ci.nullable = False
            pk = mt.KeyConstraint(name=pk_name, columns=pk_cols,
                                  enforcement=_enf(pk_enf, fenf))
            keys.append(pk_cols)
            info.cons.append((pk_name, doc, f"{ptr}/primary_key"))

        # unique keys
        uks = []
        for k, u in enumerate(raw.get("unique_keys") or []):
            up = f"{ptr}/unique_keys/{k}"
            ucols, miss = self._cols(
                info, [(c, f"{up}/columns/{q}") for q, c in enumerate(u["columns"])])
            uname = u.get("name") or f"uq_{name}_" + "_".join(ucols)
            self._missing(info, miss, "unique key", uname)
            uks.append(mt.KeyConstraint(name=uname, columns=ucols,
                                        enforcement=_enf(u.get("enforcement"), fenf)))
            keys.append(ucols)
            info.cons.append((uname, doc, up))
        for ci in cols:
            if ci.raw.get("unique") is True:
                uname = f"uq_{name}_{ci.name}"
                uks.append(mt.KeyConstraint(name=uname, columns=[ci.name],
                                            enforcement=_enf(None, fenf)))
                keys.append([ci.name])
                info.cons.append((uname, ci.doc, ci.ptr + "/unique"))
        info.keys = keys
        info.key_sets = {frozenset(c.lower() for c in key) for key in keys}

        mcols = [self._mcol(ci) for ci in cols]

        if is_source:
            s = d.src
            info.schema = s["schema"]
            info.node = mt.Node(
                unique_id=uid, resource_type="source", package=doc.package,
                name=name, database=s.get("database"), schema=s["schema"],
                source_name=s["name"], description=raw.get("description", ""),
                columns=mcols, primary_key=pk, unique_keys=uks,
                original_file_path=doc.rel_path)
            self.infos[uid.lower()] = info
            return info

        # checks
        checks = []
        n = 0
        for k, ck in enumerate(raw.get("checks") or []):
            cp = f"{ptr}/checks/{k}"
            cname = ck.get("name")
            if cname is None:
                n += 1
                cname = f"ck_{name}_{n}"
            self._check(info, cname, ck["expression"], doc, cp + "/expression")
            checks.append(mt.Check(name=cname, expression=ck["expression"],
                                   enforcement=_enf(ck.get("enforcement"), fenf)))
            info.cons.append((cname, doc, cp))
        for ci in cols:
            for q, ex in enumerate(ci.dchecks, 1):
                cname = f"ck_{name}_{ci.name}_{q}"
                expr = ex.replace("{column}", ci.name)
                self._check(info, cname, expr, ci.doc, ci.ptr + "/domain")
                checks.append(mt.Check(name=cname, expression=expr,
                                       enforcement=_enf(None, fenf)))
                info.cons.append((cname, ci.doc, ci.ptr + "/domain"))

        # indexes
        indexes = []
        for k, ix in enumerate(raw.get("indexes") or []):
            xp = f"{ptr}/indexes/{k}"
            icols, miss = self._cols(
                info, [(c, f"{xp}/columns/{q}") for q, c in enumerate(ix["columns"])])
            iname = ix.get("name") or f"ix_{name}_" + "_".join(icols)
            self._missing(info, miss, "index", iname)
            uniq = ix.get("unique") is True
            pg = ix.get("postgres")
            pgd = None
            if pg is not None:
                method = (pg.get("method") or "btree").lower()
                oc = pg.get("opclass")
                if oc is None:
                    oc = [None] * len(icols)
                elif len(oc) != len(icols):
                    self._err("E221", f"index {iname} of {name} has {len(oc)} "
                              f"operator class(es) for {len(icols)} column(s)",
                              doc, f"{xp}/postgres/opclass", uid)
                if uniq and method != "btree":
                    self._err("E220", f"index {iname} of {name} is unique, which "
                              f"PostgreSQL allows only with method btree",
                              doc, f"{xp}/postgres/method", uid)
                pgd = {"method": method, "opclass": list(oc)}
            indexes.append(mt.Index(name=iname, columns=icols, unique=uniq,
                                    postgres=pgd))
            info.cons.append((iname, doc, xp))

        fc = d.fc
        tags = []
        for t in list(_fcv(fc, "tags") or []) + list(raw.get("tags") or []):
            if t not in tags:
                tags.append(t)
        meta = dict(_fcv(fc, "meta") or {})
        meta.update(raw.get("meta") or {})
        schema = (raw.get("schema") or _fcv(fc, "schema")
                  or _g(self.defaults, "schema") or _g(self.target, "schema"))
        info.schema = schema
        subject_area = raw.get("subject_area")
        if subject_area is None:
            subject_area = _fcv(fc, "subject_area")
        owner = raw.get("owner")
        if owner is None:
            owner = _fcv(fc, "owner")
        grants = [mt.Grant(privilege=gr.get("privilege"), to=list(gr.get("to") or []))
                  for gr in raw.get("grants") or []]
        info.node = mt.Node(
            unique_id=uid, resource_type="entity", package=doc.package,
            name=name, database=None, schema=schema, source_name=None,
            description=raw.get("description", ""), subject_area=subject_area,
            tags=tags, owner=owner, meta=meta, columns=mcols, primary_key=pk,
            unique_keys=uks, foreign_keys=info.fks, checks=checks,
            indexes=indexes, physical=dict(raw.get("physical") or {}),
            grants=grants, renamed_from=raw.get("renamed_from"),
            original_file_path=doc.rel_path)
        self.infos[uid.lower()] = info
        return info

    def _relation_keys(self, ent_infos):
        seen = {}
        for info in ent_infos:
            rk = self.mt.relation_key(info.node)
            first = seen.get(rk)
            if first is None:
                seen[rk] = info
                continue
            self._err("E201", f"duplicate entity {info.uid}, first declared in "
                      f"{first.doc.rel_path}:{self._line(first.doc, first.ptr)}",
                      info.doc, info.ptr, info.uid)

    # -- foreign keys ------------------------------------------------------
    def _ref(self, text, rdoc, rptr, uid):
        parsed = _parse_ref(text)
        if parsed is None:
            self._err("E206", f"unresolved reference {text}", rdoc, rptr, uid)
            return None
        kind, args = parsed
        if kind == "ref":
            if len(args) == 1:
                key = f"entity.{rdoc.package}.{args[0]}"
            else:
                key = f"entity.{args[0]}.{args[1]}"
            d = self.entities.get(key.lower())
            if d is not None and not d.enabled:
                self._err("E207", f"reference {text} is to {d.uid}, which has "
                          f"enabled: false", rdoc, rptr, uid)
                return None
        else:
            key = f"source.{rdoc.package}.{args[0]}.{args[1]}"
        info = self.infos.get(key.lower())
        if info is None:
            self._err("E206", f"unresolved reference {text}", rdoc, rptr, uid)
        return info

    def _foreign_keys(self, info):
        raw = info.decl.decl
        counts = {}
        for k, f in enumerate(raw.get("foreign_keys") or []):
            fp = f"{info.ptr}/foreign_keys/{k}"
            items = [(c, f"{fp}/columns/{q}") for q, c in enumerate(f["columns"])]
            self._fk(info, f, fp, items, f["references"], info.doc,
                     fp + "/references", None, counts)
        for ci in info.cols:
            r = ci.raw.get("references")
            if r is not None:
                self._fk(info, {}, ci.ptr, [(ci.name, ci.ptr)], r, ci.doc,
                         ci.ptr + "/references", ci, counts)

    def _fk(self, info, f, fp, items, text, rdoc, rptr, ci, counts):
        ref = self._ref(text, rdoc, rptr, info.uid)
        if ref is None:
            return
        cols, miss = self._cols(info, items)
        n = counts.get(ref.uid, 0) + 1
        counts[ref.uid] = n
        fname = f.get("name") or (f"fk_{info.name}_{ref.name}"
                                  + (f"_{n}" if n > 1 else ""))
        self._missing(info, miss, "foreign key", fname)
        pk = ref.node.primary_key
        pk_cols = list(ref.keys[0]) if pk is not None else []
        if ci is not None and len(pk_cols) != 1:
            self._err("E219", f"column {ci.name} of {info.name} references "
                      f"{ref.uid}, whose primary key is not exactly one column",
                      rdoc, rptr, info.uid)
            return
        rc_w = f.get("referenced_columns")
        if ref.lenient:
            if rc_w is None:
                self._err("E208", f"foreign key {fname} of {info.name} references "
                          f"{ref.uid}, which declares no columns, so "
                          f"referenced_columns must be given", rdoc, fp, info.uid)
                return
            rc = list(rc_w)
            if len(rc) != len(cols):
                self._err("E209", f"foreign key {fname} of {info.name} has "
                          f"{len(cols)} column(s) but references {len(rc)}",
                          rdoc, fp, info.uid)
        else:
            want = [x.lower() for x in (rc_w if rc_w is not None else pk_cols)]
            rc = None
            for key in ref.keys:
                if [x.lower() for x in key] == want:
                    rc = list(key)
                    break
            if rc is None:
                rc = list(rc_w) if rc_w is not None else pk_cols
                self._err("E208", f"referenced columns ({', '.join(rc)}) of "
                          f"foreign key {fname} of {info.name} are not the "
                          f"primary key or a unique key of {ref.uid}",
                          rdoc, fp, info.uid)
            if len(rc) != len(cols):
                self._err("E209", f"foreign key {fname} of {info.name} has "
                          f"{len(cols)} column(s) but references {len(rc)}",
                          rdoc, fp, info.uid)
            for c, p in zip(cols, rc):
                cc = info.lookup.get(c.lower())
                pc = ref.lookup.get(p.lower())
                if cc is None or pc is None or cc.lt is None or pc.lt is None:
                    continue
                if not self.ts.fk_compatible(cc.lt, pc.lt):
                    self._err("E210", f"foreign key {fname} of {info.name}: column "
                              f"{cc.name} ({cc.text}) is not compatible with "
                              f"{ref.name}.{pc.name} ({pc.text})",
                              rdoc, fp, info.uid)
        card = f.get("cardinality")
        if card is None:
            card = ("one_to_one" if frozenset(c.lower() for c in cols) in info.key_sets
                    else "many_to_one")
        opt = f.get("optional")
        if opt is None:
            opt = any(info.lookup[c.lower()].nullable for c in cols
                      if c.lower() in info.lookup)
        info.fks.append(self.mt.ForeignKey(
            name=fname, columns=cols, ref_unique_id=ref.uid,
            referenced_columns=rc,
            on_delete=f.get("on_delete") or "no_action",
            on_update=f.get("on_update") or "no_action",
            cardinality=card, optional=opt,
            enforcement=_enf(f.get("enforcement"), info.fenf)))
        info.cons.append((fname, rdoc, fp))

    def _names(self, ent_infos):
        seen = {}
        for info in ent_infos:
            for cname, cdoc, cptr in info.cons:
                key = (info.schema.lower(), cname.lower())
                first = seen.get(key)
                if first is None:
                    seen[key] = info.uid
                    continue
                self._err("E217", f"constraint name {cname} is already used in "
                          f"schema {info.schema} by {first}", cdoc, cptr, info.uid)

    # -- api and manifest --------------------------------------------------
    def _api_doc(self, valid):
        first = None
        conflict = False
        for doc in valid:
            if "api" not in doc.data:
                continue
            if doc.package == self.pname:
                if first is None:
                    first = doc
                else:
                    conflict = True
                    self._err("E410", f"the project already has an api section "
                              f"in {first.rel_path}", doc, "/api", None)
            else:
                self._err("W411", f"the api section of package {doc.package} is "
                          f"ignored", doc, "/api", None, severity="warning")
        return None if conflict else first

    def _api(self, doc, manifest):
        ac = self.deps.get("api_compiler")
        res = ac.compile_api(doc.data["api"], manifest, self.pname,
                             repo_root=self.repo_root)
        issues = _g(res, "issues") or []
        for iss in issues:
            self.diags.append(Diagnostic(
                "error", _g(iss, "code"), _g(iss, "message"), doc.rel_path,
                self._line(doc, _g(iss, "pointer")), None))
        if issues:
            return None
        manifest.api = self.deps.get("api_types").api_to_dict(_g(res, "api"))
        return manifest

    def _manifest(self, infos):
        exts = _g(_g(self.project, "postgres"), "extensions") or []
        platform = {"postgres": {"extensions": list(exts)}} if exts else None
        nodes = {i.uid: i.node for i in sorted(infos, key=lambda i: i.uid)}
        d = self.defaults
        return self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=self.pname,
            target_name=_g(self.target, "target_name"),
            adapter_type=_g(self.target, "type"),
            defaults={"enforcement": _g(d, "enforcement"),
                      "strict_constraints": _g(d, "strict_constraints"),
                      "constraint_validation": _g(d, "constraint_validation")},
            nodes=nodes, api=None, platform=platform)


# ---------------------------------------------------------------------------
# library entry points

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(docs)


def compile_project(project, target, *, repo_root=None):
    mfl = _Deps(repo_root).get("model_file_loader")
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as e:
        path = _g(e, "path")
        if path and os.path.isabs(path):
            path = os.path.relpath(path, _g(project, "project_dir")).replace(os.sep, "/")
        diag = Diagnostic("error", "E101", _g(e, "message"), path,
                          _g(e, "line"), None)
        return CompileResult(None, [diag])
    return compile_documents(docs, project, target, repo_root=repo_root)
