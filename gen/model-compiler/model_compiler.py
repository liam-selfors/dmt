"""Model compiler: turns a project's model files into one validated Manifest."""

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from types import SimpleNamespace as _Rec
from typing import Any, Optional

import sqlglot
import sqlglot.errors
from sqlglot import exp

__all__ = ["Diagnostic", "CompileResult", "compile_project", "compile_documents"]


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(name, slug, repo_root):
    base = None if repo_root is None else os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    mod = sys.modules.get(name)
    mod_file = getattr(mod, "__file__", None)
    if mod_file and os.path.realpath(mod_file) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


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
# Literal and raw SQL checks
# ---------------------------------------------------------------------------

_LITERAL = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:e[+-]?[0-9]+)?"
    r"|'(?:[^']|'')*'"
    r"|true|false|null|current_timestamp|current_date",
    re.IGNORECASE,
)
_DOLLAR = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")
_REF = re.compile(r"""\s*ref\(\s*(['"])([^'"]*)\1\s*(?:,\s*(['"])([^'"]*)\3\s*)?\)\s*""")
_SRC = re.compile(r"""\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*""")
_INT_TYPES = ("smallint", "integer", "bigint")


def _scan_quoted(text, j, quote, backslash_bad):
    n = len(text)
    while j < n:
        ch = text[j]
        if backslash_bad and ch == "\\":
            return -1
        if ch == quote:
            if text[j + 1:j + 2] == quote:
                j += 2
                continue
            return j + 1
        j += 1
    return -1


def _scan_escape(text, j):
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "'":
            return j + 1
        j += 1
    return -1


def _raw_reason(text):
    if not text.strip():
        return "it is empty"
    if "\n" in text or "\r" in text:
        return "it spans more than one line"
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        two = text[i:i + 2]
        if two in ("--", "/*"):
            return f"{two} outside a string literal"
        if c == ";":
            return "; outside a string literal"
        if c in "eE" and text[i + 1:i + 2] == "'":
            i = _scan_escape(text, i + 2)
        elif c == "'":
            i = _scan_quoted(text, i + 1, "'", True)
        elif c in "\"`":
            i = _scan_quoted(text, i + 1, c, False)
        elif c == "$":
            m = _DOLLAR.match(text, i)
            if m:
                j = text.find(m.group(0), m.end())
                i = -1 if j < 0 else j + len(m.group(0))
            else:
                i += 1
        else:
            i += 1
        if i < 0:
            return "it can't be scanned"
    return None


def _enf(default, value):
    return default if value in (None, "auto") else value


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.project = project
        self.target = target
        self.repo_root = repo_root
        self.mfl = _load("model_file_loader", "model-file-loader", repo_root)
        self.ms = _load("model_schema", "model-schema", repo_root)
        self.pc = _load("project_config", "project-config", repo_root)
        self.ts = _load("type_system", "type-system", repo_root)
        self.mt = _load("manifest_types", "manifest-types", repo_root)
        self.diags = []
        self.domains = {}
        self.templates = {}
        self.entities = {}
        self.sources = {}
        self.entity_list = []
        self.source_list = []
        self.types = {}
        self.sql = {}
        self.folders = {}
        self.api_doc = None

    # -- helpers ----------------------------------------------------------

    @staticmethod
    def pkg(doc):
        return _get(_get(doc, "ref"), "package")

    @staticmethod
    def rel(doc):
        return _get(_get(doc, "ref"), "rel_path")

    def line(self, doc, pointer):
        while True:
            line = self.mfl.line_of(doc, pointer)
            if line is not None or pointer == "":
                return line
            pointer = pointer[:pointer.rfind("/")]

    def emit(self, code, message, doc, pointer, node=None, severity="error"):
        self.diags.append(Diagnostic(severity, code, message, self.rel(doc),
                                     self.line(doc, pointer), node))

    def folder(self, doc):
        ref = _get(doc, "ref")
        key = (_get(ref, "package"), _get(ref, "rel_dir"))
        if key not in self.folders:
            fc = self.pc.folder_config(self.project, key[0], key[1])
            self.folders[key] = {str(k).lstrip("+"): v for k, v in fc.items()}
        return self.folders[key]

    def parse(self, text):
        if text not in self.types:
            try:
                lt = self.ts.parse_type(text)
                self.types[text] = (lt, self.ts.format_type(lt), None)
            except self.ts.TypeParseError as exc:
                self.types[text] = (None, None, str(exc))
        return self.types[text]

    def sql_columns(self, expr):
        if expr not in self.sql:
            try:
                tree = sqlglot.parse_one(expr)
            except sqlglot.errors.SqlglotError:
                self.sql[expr] = None
            else:
                self.sql[expr] = [c.name for c in tree.find_all(exp.Column)]
        return self.sql[expr]

    @staticmethod
    def resolve(reg, pkg, name):
        if "." in name:
            pkg, name = name.split(".", 1)
        return reg.get((pkg, name.lower()))

    # -- declarations -----------------------------------------------------

    def declare(self, kind, reg, key, uid, rec, node):
        first = reg.get(key)
        if first is not None:
            self.emit("E201", f"duplicate {kind} {uid}, first declared in "
                              f"{self.rel(first.doc)}:{self.line(first.doc, first.ptr)}",
                      rec.doc, rec.ptr, node)
            return False
        reg[key] = rec
        return True

    def declare_doc(self, doc):
        pkg = self.pkg(doc)
        data = _get(doc, "data")
        for k, d in enumerate(data.get("domains", [])):
            self.declare("domain", self.domains, (pkg, d["name"].lower()),
                         f"domain.{pkg}.{d['name']}",
                         _Rec(doc=doc, ptr=f"/domains/{k}", data=d), None)
        for k, t in enumerate(data.get("templates", [])):
            self.declare("template", self.templates, (pkg, t["name"].lower()),
                         f"template.{pkg}.{t['name']}",
                         _Rec(doc=doc, ptr=f"/templates/{k}", data=t), None)
        for k, src in enumerate(data.get("sources", [])):
            for t, tbl in enumerate(src.get("tables", [])):
                uid = f"source.{pkg}.{src['name']}.{tbl['name']}"
                rec = _Rec(doc=doc, ptr=f"/sources/{k}/tables/{t}", data=tbl, source=src,
                           uid=uid, enabled=True)
                if self.declare("source table", self.sources,
                                (pkg, src["name"].lower(), tbl["name"].lower()), uid, rec, uid):
                    self.source_list.append(rec)
        for k, ent in enumerate(data.get("entities", [])):
            uid = f"entity.{pkg}.{ent['name']}"
            fc = self.folder(doc)
            fe = fc.get("enabled")
            rec = _Rec(doc=doc, ptr=f"/entities/{k}", data=ent, uid=uid, fc=fc,
                       enabled=ent.get("enabled", fe is None or bool(fe)))
            if self.declare("entity", self.entities, (pkg, ent["name"].lower()), uid, rec, uid):
                self.entity_list.append(rec)
        if "api" in data:
            if pkg == _get(self.project, "name"):
                if self.api_doc is None:
                    self.api_doc = doc
                else:
                    self.emit("E410", "the project already has an api section in "
                                      f"{self.rel(self.api_doc)}", doc, "/api")
            else:
                self.emit("W411", f"the api section of package {pkg} is ignored",
                          doc, "/api", severity="warning")

    # -- columns ----------------------------------------------------------

    def default(self, value, cname, owner, doc, ptr, node):
        if value is None:
            return None, False
        if isinstance(value, dict):
            text = value["sql"]
            reason = _raw_reason(text)
            if reason is not None:
                self.emit("E215", f"column {cname} of {owner} has an unsafe raw default: {reason}",
                          doc, ptr, node)
            return text, True
        texts = _get(doc, "scalar_texts")
        if isinstance(value, bool):
            text = texts.get(ptr)
            if text is None or text.lower() in ("true", "false"):
                return ("true" if value else "false"), False
            self.emit("E215", f"column {cname} of {owner} has the default {text}, which YAML "
                              "reads as a boolean; quote it, or write true or false",
                      doc, ptr, node)
            return text, False
        if isinstance(value, (int, float)):
            text = texts.get(ptr, str(value) if isinstance(value, int) else repr(value))
        else:
            text = value
        if not _LITERAL.fullmatch(text):
            self.emit("E215", f"column {cname} of {owner} has the default {text}, which is not "
                              "a number, a string literal, true, false, null, "
                              "current_timestamp or current_date", doc, ptr, node)
        return text, False

    def build_column(self, col, doc, ptr, owner, node):
        merged = dict(col)
        type_doc, type_ptr = doc, ptr + "/type"
        dchecks = []
        if "domain" in col:
            dom = self.resolve(self.domains, self.pkg(doc), col["domain"])
            if dom is None:
                self.emit("E203", f"unknown domain {col['domain']}", doc, ptr + "/domain", node)
            else:
                for key in ("type", "nullable", "description", "classification", "tags",
                            "accepted_values"):
                    if key not in col and key in dom.data:
                        merged[key] = dom.data[key]
                type_doc, type_ptr = dom.doc, dom.ptr + "/type"
                dchecks = [c.replace("{column}", col["name"]) for c in dom.data.get("checks", [])]
        lt, ctype = None, None
        if merged.get("type") is not None:
            lt, ctype, err = self.parse(merged["type"])
            if err is not None:
                self.emit("E205", err, type_doc, type_ptr, node)
        dflt, dsql = self.default(col.get("default"), col["name"], owner, doc,
                                  ptr + "/default", node)
        identity = merged.get("identity", False)
        if identity and lt is not None and _get(lt, "name") not in _INT_TYPES:
            self.emit("E213", f"column {col['name']} of {owner} is an identity column, but its "
                              f"type {ctype} is not smallint, integer or bigint",
                      doc, ptr + "/identity", node)
        column = self.mt.Column(
            name=col["name"], type=ctype, nullable=merged.get("nullable", True),
            default=dflt, identity=identity, description=merged.get("description", ""),
            classification=merged.get("classification"), tags=list(merged.get("tags", [])),
            accepted_values=merged.get("accepted_values"), meta=dict(col.get("meta", {})),
            renamed_from=col.get("renamed_from"), default_sql=dsql)
        return _Rec(column=column, lt=lt, dchecks=dchecks, data=col, doc=doc, ptr=ptr,
                    explicit_nullable=merged.get("nullable"))

    def add_col(self, e, col, doc, ptr, owner, code):
        rec = self.build_column(col, doc, ptr, owner, e.uid)
        low = col["name"].lower()
        if low in e.seen:
            if code == "E202":
                msg = f"duplicate column {col['name']} in {owner}"
            else:
                msg = (f"template column {col['name']} of {owner} repeats the column "
                       f"{e.seen[low].column.name}")
            self.emit(code, msg, doc, ptr, e.uid)
        else:
            e.seen[low] = rec
        e.cols.append(rec)

    def spell(self, e, names):
        return [e.seen[n.lower()].column.name if n.lower() in e.seen else n for n in names]

    def missing(self, e, names, cname, owner, where, check):
        if check:
            for n in names:
                if n.lower() not in e.seen:
                    self.emit("E211", f"column {n} of {cname} is not a column of {owner}",
                              where[0], where[1], e.uid)

    # -- keys -------------------------------------------------------------

    def build_keys(self, e, spec, owner, check):
        KeyConstraint = self.mt.KeyConstraint
        pkd = spec.get("primary_key", [])
        if not isinstance(pkd, dict):
            pkd = {"columns": pkd}
        decl = pkd["columns"]
        flagged = [r for r in e.cols if r.data.get("primary_key")]
        kptr = e.ptr + "/primary_key"
        if decl and flagged:
            self.emit("E214", f"{owner} declares its primary key both in primary_key and on "
                              "its columns", e.doc, kptr, e.uid)
        e.cons = []
        e.pk = None
        if decl:
            names, where = decl, (e.doc, kptr)
        elif flagged:
            names = [r.column.name for r in flagged]
            where = (flagged[0].doc, flagged[0].ptr + "/primary_key")
        else:
            names, where = [], None
        if names:
            pkname = pkd.get("name") or f"pk_{owner}"
            spelled = self.spell(e, names)
            self.missing(e, names, pkname, owner, where, check)
            e.pk = KeyConstraint(name=pkname, columns=spelled,
                                 enforcement=_enf(e.enf_default, pkd.get("enforcement")))
            e.cons.append((pkname,) + where)
            for c in spelled:
                rec = e.seen.get(c.lower())
                if rec is not None:
                    rec.column.nullable = False
                    if rec.explicit_nullable is True:
                        self.emit("E212", f"column {c} of {owner} is in the primary key "
                                          f"{pkname} but is declared nullable: true",
                                  rec.doc, rec.ptr + "/nullable", e.uid)
        e.uks = []
        for k, u in enumerate(spec.get("unique_keys", [])):
            where = (e.doc, f"{e.ptr}/unique_keys/{k}")
            spelled = self.spell(e, u["columns"])
            uname = u.get("name") or "uq_" + owner + "_" + "_".join(spelled)
            self.missing(e, u["columns"], uname, owner, (where[0], where[1] + "/columns"), check)
            e.uks.append(KeyConstraint(name=uname, columns=spelled,
                                       enforcement=_enf(e.enf_default, u.get("enforcement"))))
            e.cons.append((uname,) + where)
        for r in e.cols:
            if r.data.get("unique"):
                uname = f"uq_{owner}_{r.column.name}"
                e.uks.append(KeyConstraint(name=uname, columns=[r.column.name],
                                           enforcement=_enf(e.enf_default, None)))
                e.cons.append((uname, r.doc, r.ptr + "/unique"))

    # -- nodes ------------------------------------------------------------

    def build_source(self, e):
        tbl, src = e.data, e.source
        owner = tbl["name"]
        e.enf_default = "auto"
        e.cols, e.seen = [], {}
        for j, c in enumerate(tbl.get("columns", [])):
            self.add_col(e, c, e.doc, f"{e.ptr}/columns/{j}", owner, "E202")
        self.build_keys(e, tbl, owner, bool(e.cols))
        e.node = self.mt.Node(
            unique_id=e.uid, resource_type="source", package=self.pkg(e.doc), name=owner,
            database=src.get("database"), schema=src["schema"], source_name=src["name"],
            description=tbl.get("description", ""), columns=[r.column for r in e.cols],
            primary_key=e.pk, unique_keys=e.uks, original_file_path=self.rel(e.doc))

    def check_sql(self, e, cname, expr, owner, doc, ptr):
        names = self.sql_columns(expr)
        if names is None:
            self.emit("E216", f"check {cname} of {owner} is not valid SQL: {expr}", doc, ptr, e.uid)
            return
        for c in dict.fromkeys(names):
            if c.lower() not in e.seen:
                self.emit("E211", f"column {c} of check {cname} is not a column of {owner}",
                          doc, ptr, e.uid)

    def build_entity(self, e):
        mt = self.mt
        ent, doc, ptr = e.data, e.doc, e.ptr
        owner = ent["name"]
        fc = e.fc
        e.enf_default = fc.get("enforcement") or "auto"
        e.cols, e.seen = [], {}
        for j, c in enumerate(ent.get("columns", [])):
            self.add_col(e, c, doc, f"{ptr}/columns/{j}", owner, "E202")
        for t, tname in enumerate(ent.get("templates", [])):
            tpl = self.resolve(self.templates, self.pkg(doc), tname)
            if tpl is None:
                self.emit("E204", f"unknown template {tname}", doc, f"{ptr}/templates/{t}", e.uid)
                continue
            for j, c in enumerate(tpl.data["columns"]):
                self.add_col(e, c, tpl.doc, f"{tpl.ptr}/columns/{j}", owner, "E218")
        self.build_keys(e, ent, owner, True)
        e.tail = []
        checks = []
        n = 0
        specs = []
        for k, ch in enumerate(ent.get("checks", [])):
            if "name" in ch:
                cname = ch["name"]
            else:
                n += 1
                cname = f"ck_{owner}_{n}"
            specs.append((cname, ch["expression"], ch.get("enforcement"), doc, f"{ptr}/checks/{k}"))
        for r in e.cols:
            for m, expr in enumerate(r.dchecks, 1):
                specs.append((f"ck_{owner}_{r.column.name}_{m}", expr, None, r.doc,
                              r.ptr + "/domain"))
        for cname, expr, enforcement, cdoc, cptr in specs:
            self.check_sql(e, cname, expr, owner, cdoc, cptr)
            checks.append(mt.Check(name=cname, expression=expr,
                                   enforcement=_enf(e.enf_default, enforcement)))
            e.tail.append((cname, cdoc, cptr))
        indexes = []
        for k, ix in enumerate(ent.get("indexes", [])):
            iptr = f"{ptr}/indexes/{k}"
            spelled = self.spell(e, ix["columns"])
            iname = ix.get("name") or "ix_" + owner + "_" + "_".join(spelled)
            self.missing(e, ix["columns"], iname, owner, (doc, iptr + "/columns"), True)
            indexes.append(mt.Index(name=iname, columns=spelled, unique=ix.get("unique", False)))
            e.tail.append((iname, doc, iptr))
        e.node = mt.Node(
            unique_id=e.uid, resource_type="entity", package=self.pkg(doc), name=owner,
            schema=(ent.get("schema") or fc.get("schema")
                    or _get(self.project, "defaults").get("schema")
                    or _get(self.target, "schema")),
            description=ent.get("description", ""),
            subject_area=ent.get("subject_area", fc.get("subject_area")),
            tags=list(dict.fromkeys(list(fc.get("tags") or []) + list(ent.get("tags", [])))),
            owner=ent.get("owner", fc.get("owner")),
            meta={**(fc.get("meta") or {}), **ent.get("meta", {})},
            columns=[r.column for r in e.cols], primary_key=e.pk, unique_keys=e.uks,
            checks=checks, indexes=indexes, physical=dict(ent.get("physical", {})),
            grants=[mt.Grant(privilege=g["privilege"], to=list(g["to"]))
                    for g in ent.get("grants", [])],
            renamed_from=ent.get("renamed_from"), original_file_path=self.rel(doc))

    # -- foreign keys -----------------------------------------------------

    def resolve_ref(self, text, doc, ptr, uid):
        pkg = self.pkg(doc)
        target = None
        m = _REF.fullmatch(text)
        if m:
            name = m.group(2)
            if m.group(4) is not None:
                pkg, name = m.group(2), m.group(4)
            target = self.entities.get((pkg, name.lower()))
        else:
            m = _SRC.fullmatch(text)
            if m:
                target = self.sources.get((pkg, m.group(2).lower(), m.group(4).lower()))
        if target is None:
            self.emit("E206", f"unresolved reference {text}", doc, ptr, uid)
            return None
        if not target.enabled:
            self.emit("E207", f"reference {text} names the disabled entity {target.uid}",
                      doc, ptr, uid)
            return None
        return target

    def ref_columns(self, e, fk, target, pk_cols, fkname, owner, doc, ptr):
        given = fk.get("referenced_columns")
        tnode = target.node
        if not target.cols:
            if given is None:
                self.emit("E208", f"foreign key {fkname} of {owner} must list its "
                                  f"referenced_columns, as {target.uid} declares no columns",
                          doc, ptr, e.uid)
                return []
            return list(given)
        ref = list(given) if given is not None else pk_cols
        low = [c.lower() for c in ref]
        for key in [k for k in [tnode.primary_key] + list(tnode.unique_keys) if k is not None]:
            if [c.lower() for c in key.columns] == low:
                return list(key.columns)
        self.emit("E208", f"foreign key {fkname} of {owner} references ({', '.join(ref)}) of "
                          f"{target.uid}, which is not its primary key or a unique key",
                  doc, ptr, e.uid)
        return ref

    def build_fks(self, e):
        ent = e.data
        owner = ent["name"]
        specs = []
        for k, fk in enumerate(ent.get("foreign_keys", [])):
            base = f"{e.ptr}/foreign_keys/{k}"
            specs.append((fk, e.doc, base, base + "/references", False))
        for r in e.cols:
            if r.data.get("references") is not None:
                specs.append(({"columns": [r.column.name], "references": r.data["references"]},
                              r.doc, r.ptr, r.ptr + "/references", True))
        keysets = [{c.lower() for c in k.columns}
                   for k in [e.pk] + list(e.uks) if k is not None]
        counts = {}
        fks = []
        e.fk_cons = []
        for fk, fdoc, base, rptr, short in specs:
            target = self.resolve_ref(fk["references"], fdoc, rptr, e.uid)
            if target is None:
                continue
            tnode = target.node
            pk_cols = list(tnode.primary_key.columns) if tnode.primary_key is not None else []
            if short:
                if len(pk_cols) != 1:
                    self.emit("E219", f"column {fk['columns'][0]} of {owner} references "
                                      f"{target.uid}, whose primary key is not exactly one column",
                              fdoc, rptr, e.uid)
                    continue
                fk = dict(fk, referenced_columns=pk_cols)
            counts[target.uid] = counts.get(target.uid, 0) + 1
            if "name" in fk:
                fkname = fk["name"]
            else:
                fkname = f"fk_{owner}_{tnode.name}"
                if counts[target.uid] > 1:
                    fkname += f"_{counts[target.uid]}"
            spelled = self.spell(e, fk["columns"])
            self.missing(e, fk["columns"], fkname, owner, (fdoc, base + "/columns"), True)
            ref_cols = self.ref_columns(e, fk, target, pk_cols, fkname, owner, fdoc,
                                        base + "/referenced_columns")
            if ref_cols and len(ref_cols) != len(spelled):
                self.emit("E209", f"foreign key {fkname} of {owner} has {len(spelled)} columns "
                                  f"but {len(ref_cols)} referenced columns", fdoc, base, e.uid)
            for c, p in zip(spelled, ref_cols):
                crec = e.seen.get(c.lower())
                prec = target.seen.get(p.lower())
                if crec is None or prec is None or crec.lt is None or prec.lt is None:
                    continue
                if not self.ts.fk_compatible(crec.lt, prec.lt):
                    self.emit("E210", f"foreign key {fkname} of {owner}: column {owner}.{c} "
                                      f"{crec.column.type} is not compatible with "
                                      f"{tnode.name}.{p} {prec.column.type}",
                              fdoc, base, e.uid)
            child = {c.lower() for c in spelled}
            optional = any(e.seen[c.lower()].column.nullable
                           for c in spelled if c.lower() in e.seen)
            fks.append(self.mt.ForeignKey(
                name=fkname, columns=spelled, ref_unique_id=target.uid,
                referenced_columns=ref_cols,
                on_delete=fk.get("on_delete", "no_action"),
                on_update=fk.get("on_update", "no_action"),
                cardinality=fk.get("cardinality",
                                   "one_to_one" if child in keysets else "many_to_one"),
                optional=fk.get("optional", optional),
                enforcement=_enf(e.enf_default, fk.get("enforcement"))))
            e.fk_cons.append((fkname, fdoc, base))
        e.node.foreign_keys = fks

    # -- cross-entity checks ----------------------------------------------

    def check_relations(self, built):
        firsts = {}
        for e in built:
            key = self.mt.relation_key(e.node)
            first = firsts.get(key)
            if first is not None:
                self.emit("E201", f"duplicate entity {e.uid}, first declared in "
                                  f"{self.rel(first.doc)}:{self.line(first.doc, first.ptr)}",
                          e.doc, e.ptr, e.uid)
            else:
                firsts[key] = e

    def check_names(self, built):
        used = {}
        for e in built:
            schema = e.node.schema
            for name, doc, ptr in e.cons + e.fk_cons + e.tail:
                key = (schema.lower(), name.lower())
                if key in used:
                    self.emit("E217", f"constraint name {name} is already used in schema "
                                      f"{schema} by {used[key]}", doc, ptr, e.uid)
                else:
                    used[key] = e.uid

    # -- driver -----------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = self.ms.validate(_get(doc, "data"))
            for issue in issues:
                self.emit("E102", _get(issue, "message"), doc, _get(issue, "pointer"))
            if not issues:
                valid.append(doc)
        for doc in valid:
            self.declare_doc(doc)
        for e in self.source_list:
            self.build_source(e)
        built = [e for e in self.entity_list if e.enabled]
        for e in built:
            self.build_entity(e)
        self.check_relations(built)
        for e in built:
            self.build_fks(e)
        self.check_names(built)

        nodes = {e.uid: e.node for e in built + self.source_list}
        defaults = _get(self.project, "defaults")
        manifest = self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=_get(self.project, "name"),
            target_name=_get(self.target, "target_name"),
            adapter_type=_get(self.target, "type"),
            defaults={"enforcement": defaults["enforcement"],
                      "strict_constraints": defaults["strict_constraints"],
                      "constraint_validation": defaults["constraint_validation"]},
            nodes={uid: nodes[uid] for uid in sorted(nodes)})

        if self.api_doc is not None and not any(d.severity == "error" for d in self.diags):
            ac = _load("api_compiler", "api-compiler", self.repo_root)
            at = _load("api_types", "api-types", self.repo_root)
            res = ac.compile_api(_get(self.api_doc, "data")["api"], manifest,
                                 _get(self.project, "name"), repo_root=self.repo_root)
            issues = _get(res, "issues")
            for iss in issues:
                self.emit(_get(iss, "code"), _get(iss, "message"), self.api_doc,
                          _get(iss, "pointer"))
            if not issues:
                manifest.api = at.api_to_dict(_get(res, "api"))

        diags = sorted(self.diags, key=lambda d: (d.path or "", d.line or 0, d.code))
        result = CompileResult(None, diags)
        if result.ok:
            result.manifest = manifest
        return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    mfl = _load("model_file_loader", "model-file-loader", repo_root)
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as exc:
        path = _get(exc, "path")
        if path is not None and os.path.isabs(path):
            path = os.path.relpath(path, _get(project, "project_dir")).replace(os.sep, "/")
        return CompileResult(None, [Diagnostic("error", "E101", _get(exc, "message"), path,
                                               _get(exc, "line"), None)])
    return compile_documents(docs, project, target, repo_root=repo_root)
