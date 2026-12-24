"""Model compiler: turns a project's RawDocuments into one validated Manifest."""

import dataclasses
import importlib.util
import os
import re
import sys
from typing import Any, Optional

import sqlglot
import sqlglot.errors
from sqlglot import expressions as _exp


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

_SLUGS = {
    "model_file_loader": "model-file-loader",
    "model_schema": "model-schema",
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


def _dep_file(modname, repo_root):
    slug = _SLUGS[modname]
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(base, modname, "__init__.py")


def _load(modname, repo_root):
    path = os.path.realpath(_dep_file(modname, repo_root))
    existing = sys.modules.get(modname)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    if os.path.basename(path) == "__init__.py":
        spec = importlib.util.spec_from_file_location(
            modname, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _fcv(fc, key):
    v = _get(fc, "+" + key)
    return _get(fc, key) if v is None else v


# --------------------------------------------------------------------------
# Public types
# --------------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: Optional[str] = None
    line: Optional[int] = None
    node: Optional[str] = None

    def __str__(self):
        head = "%s %s: %s" % (self.severity, self.code, self.message)
        if self.path is None:
            return head
        if self.line is None:
            return "%s: %s" % (self.path, head)
        return "%s:%s: %s" % (self.path, self.line, head)


@dataclasses.dataclass
class CompileResult:
    manifest: Any = None
    diagnostics: list = dataclasses.field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# --------------------------------------------------------------------------
# Defaults (R-COMP-016, R-COMP-023)
# --------------------------------------------------------------------------

_LITERAL = re.compile(
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
    r"|'(?:[^']|'')*'"
    r"|(?i:true|false|null|current_timestamp|current_date)")
_LEADING_ZERO = re.compile(r"^[+-]?0\d")
_DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_CANT = "it can't be scanned"


def _strip_zeros(text):
    sign = text[0] if text[0] in "+-" else ""
    rest = text[len(sign):].lstrip("0")
    if not rest[:1].isdigit():
        rest = "0" + rest
    return sign + rest


def _is_ident(ch):
    return ch.isalnum() or ch in "_$"


def _close(text, j, q, mode):
    """Index after the closing quote q, or None when it can't be scanned."""
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\" and mode == "escape":
            j += 2
            continue
        if ch == "\\" and mode == "plain":
            return None
        if ch == q:
            if j + 1 < n and text[j + 1] == q:
                j += 2
                continue
            return j + 1
        j += 1
    return None


def _raw_problem(text):
    if not text.strip():
        return "it is empty"
    if "\n" in text or "\r" in text:
        return "it spans more than one line"
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch in "eE" and text.startswith("'", i + 1) and (i == 0 or not _is_ident(text[i - 1])):
            j = _close(text, i + 2, "'", "escape")
        elif ch == "'":
            j = _close(text, i + 1, "'", "plain")
        elif ch in "\"`":
            j = _close(text, i + 1, ch, "ident")
        elif ch == "$" and _DOLLAR.match(text, i):
            m = _DOLLAR.match(text, i)
            close = text.find(m.group(0), m.end())
            j = None if close < 0 else close + len(m.group(0))
        elif ch == ";":
            return "; outside a string literal"
        elif text.startswith("--", i):
            return "-- outside a string literal"
        elif text.startswith("/*", i):
            return "/* outside a string literal"
        else:
            i += 1
            continue
        if j is None:
            return _CANT
        i = j
    return None


# --------------------------------------------------------------------------
# Ref expressions
# --------------------------------------------------------------------------

_REF1 = re.compile(r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*\)\s*$""")
_REF2 = re.compile(r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*$""")
_SRC = re.compile(r"""^\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*$""")


# --------------------------------------------------------------------------
# Compiler
# --------------------------------------------------------------------------

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.mfl = _load("model_file_loader", repo_root)
        self.ms = _load("model_schema", repo_root)
        self.pc = _load("project_config", repo_root)
        self.ts = _load("type_system", repo_root)
        self.mt = _load("manifest_types", repo_root)
        self.diags = []
        self.first = {}
        self.entities = {}
        self.entity_order = []
        self.domains = {}
        self.templates = {}
        self.sources = {}
        self.source_order = []
        self.folders = {}
        self.types = {}
        self.relations = {}

    # -- helpers ----------------------------------------------------------

    def report(self, code, message, doc, pointer, node, severity="error"):
        line = self.mfl.line_of(doc, pointer)
        path = _get(_get(doc, "ref"), "rel_path")
        self.diags.append(Diagnostic(severity, code, message, path, line, node))

    def has_errors(self):
        return any(d.severity == "error" for d in self.diags)

    def folder(self, doc):
        ref = _get(doc, "ref")
        key = (_get(ref, "package"), _get(ref, "rel_dir"))
        if key not in self.folders:
            self.folders[key] = self.pc.folder_config(self.project, key[0], key[1]) or {}
        return self.folders[key]

    def parse_type(self, text):
        if text not in self.types:
            try:
                lt = self.ts.parse_type(text)
                self.types[text] = (lt, self.ts.format_type(lt), None)
            except self.ts.TypeParseError as exc:
                self.types[text] = (None, text, str(exc))
        return self.types[text]

    @staticmethod
    def resolve(table, ref, pkg):
        if "." in ref:
            pkg, ref = ref.split(".", 1)
        return table.get((pkg.lower(), ref.lower()))

    @staticmethod
    def spell(names, lookup):
        return [lookup[n.lower()]["name"] if n.lower() in lookup else n for n in names]

    def unknown(self, names, label, owner, lookup, doc, ptr, uid):
        for n in names:
            if n.lower() not in lookup:
                self.report("E211", "%s of %s names the unknown column %s" % (label, owner, n),
                            doc, ptr, uid)

    # -- declarations -----------------------------------------------------

    def declare(self, kind, uid, doc, ptr, node):
        key = uid.lower()
        if key in self.first:
            self.report("E201", "duplicate %s %s, first declared in %s" % (kind, uid, self.first[key]),
                        doc, ptr, node)
            return False
        path = _get(_get(doc, "ref"), "rel_path")
        self.first[key] = "%s:%s" % (path, self.mfl.line_of(doc, ptr))
        return True

    def enabled(self, e, doc):
        ev = e.get("enabled")
        if ev is not None:
            return bool(ev)
        fv = _fcv(self.folder(doc), "enabled")
        return fv is None or bool(fv)

    def collect(self, docs):
        for doc in docs:
            data = _get(doc, "data")
            pkg = _get(_get(doc, "ref"), "package")
            for i, e in enumerate(data.get("entities") or []):
                ptr = "/entities/%d" % i
                uid = "entity.%s.%s" % (pkg, e["name"])
                if self.declare("entity", uid, doc, ptr, uid):
                    info = {"data": e, "doc": doc, "ptr": ptr, "pkg": pkg, "name": e["name"],
                            "uid": uid, "enabled": self.enabled(e, doc), "no_columns": False}
                    self.entities[(pkg.lower(), e["name"].lower())] = info
                    self.entity_order.append(info)
            for kind, table, key in (("domain", self.domains, "domains"),
                                     ("template", self.templates, "templates")):
                for i, d in enumerate(data.get(key) or []):
                    ptr = "/%s/%d" % (key, i)
                    if self.declare(kind, "%s.%s.%s" % (kind, pkg, d["name"]), doc, ptr, None):
                        table[(pkg.lower(), d["name"].lower())] = {
                            "data": d, "doc": doc, "ptr": ptr, "pkg": pkg}
            for si, s in enumerate(data.get("sources") or []):
                for ti, t in enumerate(s.get("tables") or []):
                    ptr = "/sources/%d/tables/%d" % (si, ti)
                    uid = "source.%s.%s.%s" % (pkg, s["name"], t["name"])
                    if self.declare("source table", uid, doc, ptr, uid):
                        info = {"data": t, "source": s, "doc": doc, "ptr": ptr, "pkg": pkg,
                                "name": t["name"], "uid": uid, "enabled": True}
                        self.sources[(pkg.lower(), s["name"].lower(), t["name"].lower())] = info
                        self.source_order.append(info)

    # -- columns ----------------------------------------------------------

    @staticmethod
    def record(c, doc, ptr, pkg):
        return {"data": c, "doc": doc, "ptr": ptr, "pkg": pkg, "name": c["name"]}

    def columns(self, cols, owner, uid):
        lookup = {}
        for r in cols:
            low = r["name"].lower()
            if low in lookup:
                self.report("E202", "duplicate column %s of %s" % (r["name"], owner),
                            r["doc"], r["ptr"], uid)
            else:
                lookup[low] = r
            self.expand(r, owner, uid)
        return lookup

    def expand(self, r, owner, uid):
        c = r["data"]
        merged = dict(c)
        type_doc, type_ptr = r["doc"], r["ptr"] + "/type"
        dchecks = []
        d = c.get("domain")
        if d is not None:
            dom = self.resolve(self.domains, d, r["pkg"])
            if dom is None:
                self.report("E203", "unknown domain %s" % d, r["doc"], r["ptr"] + "/domain", uid)
            else:
                dd = dom["data"]
                for k in ("type", "nullable", "description", "classification", "tags",
                          "accepted_values"):
                    if k not in c and k in dd:
                        merged[k] = dd[k]
                if "type" not in c:
                    type_doc, type_ptr = dom["doc"], dom["ptr"] + "/type"
                for n, expr in enumerate(dd.get("checks") or [], 1):
                    dchecks.append(("ck_%s_%s_%d" % (owner, r["name"], n),
                                    expr.replace("{column}", r["name"]),
                                    dom["doc"], "%s/checks/%d" % (dom["ptr"], n - 1)))
        lt, type_text = None, None
        if merged.get("type") is not None:
            lt, type_text, problem = self.parse_type(merged["type"])
            if problem is not None:
                self.report("E205", problem, type_doc, type_ptr, uid)
        if c.get("identity") is True and lt is not None and \
                _get(lt, "name") not in ("smallint", "integer", "bigint"):
            self.report("E213", "column %s of %s is an identity column, which needs the type "
                        "smallint, integer or bigint, not %s" % (r["name"], owner, type_text),
                        r["doc"], r["ptr"] + "/identity", uid)
        r["merged"] = merged
        r["lt"] = lt
        r["type_text"] = type_text
        r["dchecks"] = dchecks
        r["default"], r["default_sql"] = self.default_of(r, owner, uid)

    def default_of(self, r, owner, uid):
        v = r["data"].get("default")
        if v is None:
            return None, False
        doc, ptr, cname = r["doc"], r["ptr"] + "/default", r["name"]
        if isinstance(v, dict):
            text = v.get("sql")
            reason = _raw_problem(text)
            if reason is not None:
                self.report("E215", "column %s of %s has an unsafe raw default: %s"
                            % (cname, owner, reason), doc, ptr, uid)
            return text, True
        rec = (_get(doc, "scalar_texts") or {}).get(ptr)
        if isinstance(v, bool):
            if rec is None or rec.lower() in ("true", "false"):
                return ("true" if v else "false"), False
            self.report("E215", "column %s of %s has the default %s, which YAML reads as a "
                        "boolean; quote it, or write true or false" % (cname, owner, rec),
                        doc, ptr, uid)
            return rec, False
        if isinstance(v, (int, float)):
            text = rec if rec is not None else (str(v) if isinstance(v, int) else repr(v))
            if _LEADING_ZERO.match(text):
                self.report("E215", "column %s of %s has the default %s, whose leading zero YAML "
                            "may read as octal; write it without the zero (%s), or quote it on "
                            "a text column" % (cname, owner, text, _strip_zeros(text)),
                            doc, ptr, uid)
                return text, False
        else:
            text = v
        if not _LITERAL.fullmatch(text):
            self.report("E215", "column %s of %s has the default %s, which is not a number, a "
                        "quoted string, true, false, null, current_timestamp or current_date"
                        % (cname, owner, text), doc, ptr, uid)
        return text, False

    def column_obj(self, r):
        m = r["merged"]
        av = m.get("accepted_values")
        return self.mt.Column(
            name=r["name"], type=r["type_text"], nullable=r["nullable"],
            default=r["default"], identity=bool(m.get("identity")),
            description=m.get("description") or "", classification=m.get("classification"),
            tags=list(m.get("tags") or []), accepted_values=None if av is None else list(av),
            meta=dict(m.get("meta") or {}), renamed_from=m.get("renamed_from"),
            default_sql=r["default_sql"])

    # -- keys -------------------------------------------------------------

    @staticmethod
    def enforce(v, fenf):
        if v in (None, "auto") and fenf:
            return fenf
        return v or "auto"

    def keys(self, owner, data, doc, ptr, cols, lookup, strict, uid, fenf):
        mt = self.mt
        decl = data.get("primary_key")
        flagged = [r for r in cols if r["data"].get("primary_key") is True]
        pk_ptr = ptr + "/primary_key"
        pk_name, pk_enf = None, None
        if decl:
            if isinstance(decl, dict):
                names = decl.get("columns") or []
                pk_name, pk_enf = decl.get("name"), decl.get("enforcement")
            else:
                names = decl
            at = (doc, pk_ptr)
            if flagged:
                self.report("E214", "%s declares its primary key both as primary_key and on its "
                            "columns" % owner, doc, pk_ptr, uid)
        else:
            names = [r["name"] for r in flagged]
            at = (flagged[0]["doc"], flagged[0]["ptr"] + "/primary_key") if flagged else None
        pk, pk_cols, cons = None, [], []
        if names:
            pk_name = pk_name or "pk_" + owner
            pk_cols = self.spell(names, lookup)
            pk = mt.KeyConstraint(name=pk_name, columns=pk_cols,
                                  enforcement=self.enforce(pk_enf, fenf))
            cons.append((pk_name, at[0], at[1]))
            if strict:
                self.unknown(names, "primary key " + pk_name, owner, lookup, at[0], at[1], uid)
            for n in names:
                r = lookup.get(n.lower())
                if r is not None:
                    if r["data"].get("nullable") is True:
                        self.report("E212", "column %s of %s is in the primary key %s, so it "
                                    "can't be nullable" % (r["name"], owner, pk_name),
                                    r["doc"], r["ptr"] + "/nullable", uid)
                    r["pk"] = True
        for r in cols:
            if r.get("pk"):
                r["nullable"] = False
            else:
                nv = r["merged"].get("nullable")
                r["nullable"] = True if nv is None else bool(nv)
        uks, uk_cols = [], []
        for k, uk in enumerate(data.get("unique_keys") or []):
            uptr = "%s/unique_keys/%d" % (ptr, k)
            names = uk.get("columns") or []
            spelled = self.spell(names, lookup)
            nm = uk.get("name") or "uq_%s_%s" % (owner, "_".join(spelled))
            if strict:
                self.unknown(names, "unique key " + nm, owner, lookup, doc, uptr, uid)
            uks.append(mt.KeyConstraint(name=nm, columns=spelled,
                                        enforcement=self.enforce(uk.get("enforcement"), fenf)))
            uk_cols.append(spelled)
            cons.append((nm, doc, uptr))
        for r in cols:
            if r["data"].get("unique") is True:
                nm = "uq_%s_%s" % (owner, r["name"])
                uks.append(mt.KeyConstraint(name=nm, columns=[r["name"]],
                                            enforcement=self.enforce(None, fenf)))
                uk_cols.append([r["name"]])
                cons.append((nm, r["doc"], r["ptr"] + "/unique"))
        return pk, pk_cols, uks, uk_cols, cons

    def check_expr(self, nm, expr, owner, lookup, doc, ptr, uid):
        try:
            tree = sqlglot.parse_one(expr)
        except sqlglot.errors.SqlglotError:
            self.report("E216", "check %s of %s is not valid SQL: %s" % (nm, owner, expr),
                        doc, ptr, uid)
            return
        seen = set()
        for col in tree.find_all(_exp.Column):
            low = col.name.lower()
            if low not in lookup and low not in seen:
                seen.add(low)
                self.report("E211", "check %s of %s names the unknown column %s"
                            % (nm, owner, col.name), doc, ptr, uid)

    # -- entities ---------------------------------------------------------

    def build_entity(self, info):
        mt = self.mt
        e, doc, ptr, pkg, name, uid = (info["data"], info["doc"], info["ptr"], info["pkg"],
                                       info["name"], info["uid"])
        fc = self.folder(doc)
        fenf = _fcv(fc, "enforcement") or None
        cols = [self.record(c, doc, "%s/columns/%d" % (ptr, j), pkg)
                for j, c in enumerate(e.get("columns") or [])]
        names = {r["name"].lower() for r in cols}
        for k, tname in enumerate(e.get("templates") or []):
            tptr = "%s/templates/%d" % (ptr, k)
            tpl = self.resolve(self.templates, tname, pkg)
            if tpl is None:
                self.report("E204", "unknown template %s" % tname, doc, tptr, uid)
                continue
            for j, c in enumerate(tpl["data"].get("columns") or []):
                if c["name"].lower() in names:
                    self.report("E218", "column %s of template %s is already a column of %s"
                                % (c["name"], tname, name), doc, tptr, uid)
                    continue
                names.add(c["name"].lower())
                cols.append(self.record(c, tpl["doc"], "%s/columns/%d" % (tpl["ptr"], j),
                                        tpl["pkg"]))
        lookup = self.columns(cols, name, uid)
        pk, pk_cols, uks, uk_cols, cons = self.keys(name, e, doc, ptr, cols, lookup, True,
                                                    uid, fenf)

        tail = []
        indexes = []
        for k, ix in enumerate(e.get("indexes") or []):
            iptr = "%s/indexes/%d" % (ptr, k)
            inames = ix.get("columns") or []
            spelled = self.spell(inames, lookup)
            nm = ix.get("name") or "ix_%s_%s" % (name, "_".join(spelled))
            self.unknown(inames, "index " + nm, name, lookup, doc, iptr, uid)
            indexes.append(mt.Index(name=nm, columns=spelled, unique=bool(ix.get("unique"))))
            tail.append((nm, doc, iptr))

        checks = []
        n = 0
        for k, ck in enumerate(e.get("checks") or []):
            cptr = "%s/checks/%d" % (ptr, k)
            nm = ck.get("name")
            if not nm:
                n += 1
                nm = "ck_%s_%d" % (name, n)
            self.check_expr(nm, ck["expression"], name, lookup, doc, cptr, uid)
            checks.append(mt.Check(name=nm, expression=ck["expression"],
                                   enforcement=self.enforce(ck.get("enforcement"), fenf)))
            tail.append((nm, doc, cptr))
        for r in cols:
            for nm, expr, ddoc, dptr in r["dchecks"]:
                self.check_expr(nm, expr, name, lookup, ddoc, dptr, uid)
                checks.append(mt.Check(name=nm, expression=expr,
                                       enforcement=self.enforce(None, fenf)))
                tail.append((nm, ddoc, dptr))

        ftags = _fcv(fc, "tags") or []
        if isinstance(ftags, str):
            ftags = [ftags]
        tags = []
        for t in list(ftags) + list(e.get("tags") or []):
            if t not in tags:
                tags.append(t)
        meta = dict(_fcv(fc, "meta") or {})
        meta.update(e.get("meta") or {})
        defaults = _get(self.project, "defaults") or {}
        schema = (e.get("schema") or _fcv(fc, "schema") or defaults.get("schema")
                  or _get(self.target, "schema"))
        sa = e.get("subject_area")
        owner = e.get("owner")
        node = mt.Node(
            unique_id=uid, resource_type="entity", package=pkg, name=name, database=None,
            schema=schema, source_name=None, description=e.get("description") or "",
            subject_area=_fcv(fc, "subject_area") if sa is None else sa, tags=tags,
            owner=_fcv(fc, "owner") if owner is None else owner, meta=meta,
            columns=[self.column_obj(r) for r in cols], primary_key=pk, unique_keys=uks,
            foreign_keys=[], checks=checks, indexes=indexes,
            physical=dict(e.get("physical") or {}),
            grants=[mt.Grant(privilege=g["privilege"], to=list(g["to"]))
                    for g in e.get("grants") or []],
            renamed_from=e.get("renamed_from"),
            original_file_path=_get(_get(doc, "ref"), "rel_path"))
        info.update(node=node, cols=cols, lookup=lookup, pk_cols=pk_cols, uk_cols=uk_cols,
                    schema=schema, fenf=fenf, cons_head=cons, cons_tail=tail, cons_fk=[])

        rk = mt.relation_key(node)
        first = self.relations.get(rk)
        if first is not None:
            self.report("E201", "entity %s has the same relation as entity %s, first declared "
                        "in %s" % (uid, first[0], first[1]), doc, ptr, uid)
        else:
            self.relations[rk] = (uid, self.first[uid.lower()])

    # -- sources ----------------------------------------------------------

    def build_source(self, info):
        mt = self.mt
        t, s, doc, ptr, pkg, name, uid = (info["data"], info["source"], info["doc"], info["ptr"],
                                          info["pkg"], info["name"], info["uid"])
        cols = [self.record(c, doc, "%s/columns/%d" % (ptr, j), pkg)
                for j, c in enumerate(t.get("columns") or [])]
        lookup = self.columns(cols, name, uid)
        no_columns = not cols
        pk, pk_cols, uks, uk_cols, _ = self.keys(name, t, doc, ptr, cols, lookup,
                                                 not no_columns, uid, None)
        node = mt.Node(
            unique_id=uid, resource_type="source", package=pkg, name=name,
            database=s.get("database"), schema=s["schema"], source_name=s["name"],
            description=t.get("description") or "",
            columns=[self.column_obj(r) for r in cols], primary_key=pk, unique_keys=uks,
            original_file_path=_get(_get(doc, "ref"), "rel_path"))
        info.update(node=node, cols=cols, lookup=lookup, pk_cols=pk_cols, uk_cols=uk_cols,
                    no_columns=no_columns)

    # -- foreign keys -----------------------------------------------------

    def resolve_ref(self, text, pkg):
        m = _REF1.match(text)
        if m:
            return self.entities.get((pkg.lower(), m.group(2).lower()))
        m = _REF2.match(text)
        if m:
            return self.entities.get((m.group(2).lower(), m.group(4).lower()))
        m = _SRC.match(text)
        if m:
            return self.sources.get((pkg.lower(), m.group(2).lower(), m.group(4).lower()))
        return None

    def build_fks(self, info):
        mt = self.mt
        e, doc, ptr, pkg, name, uid = (info["data"], info["doc"], info["ptr"], info["pkg"],
                                       info["name"], info["uid"])
        lookup = info["lookup"]
        items = []
        for k, fk in enumerate(e.get("foreign_keys") or []):
            items.append((fk, doc, "%s/foreign_keys/%d" % (ptr, k), pkg,
                          fk.get("columns") or [], False))
        for r in info["cols"]:
            ref = r["data"].get("references")
            if ref is not None:
                items.append(({"references": ref}, r["doc"], r["ptr"] + "/references",
                              r["pkg"], [r["name"]], True))
        child_keys = [{c.lower() for c in info["pk_cols"]}] + \
            [{c.lower() for c in k} for k in info["uk_cols"]]
        counts = {}
        for fk, fdoc, fptr, rpkg, names, shorthand in items:
            text = fk["references"]
            tgt = self.resolve_ref(text, rpkg)
            if tgt is None:
                self.report("E206", "unresolved reference %s" % text, fdoc, fptr, uid)
                continue
            if not tgt["enabled"]:
                self.report("E207", "reference %s names the disabled entity %s"
                            % (text, tgt["uid"]), fdoc, fptr, uid)
                continue
            tuid, tpk = tgt["uid"], tgt["pk_cols"]
            if shorthand and len(tpk) != 1:
                self.report("E219", "column %s of %s references %s, whose primary key is not "
                            "exactly one column" % (names[0], name, text), fdoc, fptr, uid)
                continue
            counts[tuid] = counts.get(tuid, 0) + 1
            nm = fk.get("name") or "fk_%s_%s%s" % (
                name, tgt["name"], "_%d" % counts[tuid] if counts[tuid] > 1 else "")
            cols = self.spell(names, lookup)
            self.unknown(names, "foreign key " + nm, name, lookup, fdoc, fptr, uid)
            rc = list(tpk) if shorthand else fk.get("referenced_columns")
            if rc is None and tgt["no_columns"]:
                self.report("E208", "foreign key %s of %s references %s, a source table that "
                            "declares no columns, so it must give referenced_columns"
                            % (nm, name, tuid), fdoc, fptr, uid)
            else:
                if rc is None:
                    rc = list(tpk)
                if not tgt["no_columns"]:
                    rl = [c.lower() for c in rc]
                    match = None
                    for key in [tpk] + tgt["uk_cols"]:
                        if key and [c.lower() for c in key] == rl:
                            match = key
                            break
                    if match is None:
                        self.report("E208", "foreign key %s of %s references (%s) of %s, which "
                                    "is not its primary key or a unique key"
                                    % (nm, name, ", ".join(rc), tuid), fdoc, fptr, uid)
                    else:
                        rc = list(match)
                if len(cols) != len(rc):
                    self.report("E209", "foreign key %s of %s has %d columns but %d referenced "
                                "columns" % (nm, name, len(cols), len(rc)), fdoc, fptr, uid)
                if not tgt["no_columns"]:
                    for cc, pc in zip(cols, rc):
                        cr = lookup.get(cc.lower())
                        pr = tgt["lookup"].get(pc.lower())
                        if cr is None or pr is None or cr["lt"] is None or pr["lt"] is None:
                            continue
                        if not self.ts.fk_compatible(cr["lt"], pr["lt"]):
                            self.report("E210", "foreign key %s of %s: column %s (%s) is not "
                                        "compatible with %s.%s (%s)"
                                        % (nm, name, cr["name"], cr["type_text"], tgt["name"],
                                           pr["name"], pr["type_text"]), fdoc, fptr, uid)
            colset = {c.lower() for c in cols}
            card = fk.get("cardinality") or (
                "one_to_one" if colset in child_keys else "many_to_one")
            optional = fk.get("optional")
            if optional is None:
                optional = any(lookup[c.lower()]["nullable"] for c in cols if c.lower() in lookup)
            info["node"].foreign_keys.append(mt.ForeignKey(
                name=nm, columns=cols, ref_unique_id=tuid, referenced_columns=list(rc or []),
                on_delete=fk.get("on_delete") or "no_action",
                on_update=fk.get("on_update") or "no_action",
                cardinality=card, optional=bool(optional),
                enforcement=self.enforce(fk.get("enforcement"), info["fenf"])))
            info["cons_fk"].append((nm, fdoc, fptr))

    def check_names(self, infos):
        seen = {}
        for info in infos:
            schema = info["schema"]
            for nm, doc, ptr in info["cons_head"] + info["cons_fk"] + info["cons_tail"]:
                key = (schema.lower(), nm.lower())
                if key in seen:
                    self.report("E217", "constraint name %s is already used by %s in schema %s"
                                % (nm, seen[key], schema), doc, ptr, info["uid"])
                else:
                    seen[key] = info["uid"]

    # -- api --------------------------------------------------------------

    def api_doc(self, docs):
        pname = _get(self.project, "name")
        first = None
        for doc in docs:
            if "api" not in _get(doc, "data"):
                continue
            pkg = _get(_get(doc, "ref"), "package")
            if pkg == pname:
                if first is None:
                    first = doc
                else:
                    self.report("E410", "the project already has an api section in %s"
                                % _get(_get(first, "ref"), "rel_path"), doc, "/api", None)
            else:
                self.report("W411", "the api section of package %s is ignored" % pkg,
                            doc, "/api", None, severity="warning")
        return first

    def compile_api(self, doc, manifest):
        ac = _load("api_compiler", self.repo_root)
        at = _load("api_types", self.repo_root)
        res = ac.compile_api(_get(doc, "data")["api"], manifest, _get(self.project, "name"),
                             repo_root=self.repo_root)
        issues = _get(res, "issues") or []
        path = _get(_get(doc, "ref"), "rel_path")
        for iss in issues:
            p = _get(iss, "pointer")
            while True:
                line = self.mfl.line_of(doc, p)
                if line is not None or p == "":
                    break
                p = p.rsplit("/", 1)[0]
            self.diags.append(Diagnostic("error", _get(iss, "code"), _get(iss, "message"),
                                         path, line, None))
        if not issues:
            manifest.api = at.api_to_dict(_get(res, "api"))

    # -- driver -----------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = self.ms.validate(_get(doc, "data"))
            if issues:
                for issue in issues:
                    self.report("E102", _get(issue, "message"), doc, _get(issue, "pointer"), None)
                continue
            valid.append(doc)
        self.collect(valid)
        api_doc = self.api_doc(valid)
        built = [info for info in self.entity_order if info["enabled"]]
        for info in built:
            self.build_entity(info)
        for info in self.source_order:
            self.build_source(info)
        for info in built:
            self.build_fks(info)
        self.check_names(built)

        nodes = {info["uid"]: info["node"] for info in built + self.source_order}
        defaults = _get(self.project, "defaults") or {}
        manifest = self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=_get(self.project, "name"),
            target_name=_get(self.target, "target_name"),
            adapter_type=_get(self.target, "type"),
            defaults={"enforcement": defaults.get("enforcement"),
                      "strict_constraints": defaults.get("strict_constraints"),
                      "constraint_validation": defaults.get("constraint_validation")},
            nodes={uid: nodes[uid] for uid in sorted(nodes)},
            api=None)
        if api_doc is not None and not self.has_errors():
            self.compile_api(api_doc, manifest)
        self.diags.sort(key=lambda d: (d.path or "", d.line or 0, d.code))
        return CompileResult(None if self.has_errors() else manifest, self.diags)


# --------------------------------------------------------------------------
# Library entry points
# --------------------------------------------------------------------------

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    mfl = _load("model_file_loader", repo_root)
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as exc:
        path = _get(exc, "path")
        if path is not None and os.path.isabs(path):
            path = os.path.relpath(path, _get(project, "project_dir")).replace(os.sep, "/")
        return CompileResult(None, [Diagnostic("error", "E101", _get(exc, "message"), path,
                                               _get(exc, "line"), None)])
    return compile_documents(docs, project, target, repo_root=repo_root)
