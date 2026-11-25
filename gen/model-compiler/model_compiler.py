"""Model Compiler: turns a project's RawDocuments into one validated Manifest."""

import copy
import dataclasses
import importlib.util
import os
import re
import sys
from typing import Any, Optional

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

__all__ = ["compile_project", "compile_documents", "CompileResult", "Diagnostic"]


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class Diagnostic:
    severity: str
    code: str
    message: str
    path: Optional[str] = None
    line: Optional[int] = None
    node: Optional[str] = None

    def __str__(self):
        return f"{self.path}:{self.line}: {self.severity} {self.code}: {self.message}"


@dataclasses.dataclass
class CompileResult:
    manifest: Any = None
    diagnostics: list = dataclasses.field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root is not None else ""
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == real:
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _fc(fc, key):
    return _get(fc, key, _get(fc, "+" + key))


def _low(names):
    return [str(n).lower() for n in names]


# ---------------------------------------------------------------------------
# Patterns
# ---------------------------------------------------------------------------

_DEFAULT_RE = re.compile(
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date",
    re.IGNORECASE,
)

_REF_RE = re.compile(
    r"""^\s*(ref|source)\(\s*(['"])([^'"]*)\2\s*(?:,\s*(['"])([^'"]*)\4\s*)?\)\s*$"""
)

_IDENTITY_TYPES = ("smallint", "integer", "bigint")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compile_project(project, target, *, repo_root=None):
    mfl = _load("model_file_loader", "model-file-loader", repo_root)
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as e:
        diag = Diagnostic("error", "E101", _get(e, "message"), _get(e, "path"), _get(e, "line"), None)
        return CompileResult(None, [diag])
    return compile_documents(docs, project, target, repo_root=repo_root)


def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------


class _Compiler:
    def __init__(self, project, target, repo_root):
        self.mt = _load("manifest_types", "manifest-types", repo_root)
        self.mfl = _load("model_file_loader", "model-file-loader", repo_root)
        self.ms = _load("model_schema", "model-schema", repo_root)
        self.pc = _load("project_config", "project-config", repo_root)
        self.ts = _load("type_system", "type-system", repo_root)
        self.project = project
        self.target = target
        self.diags = []
        self.type_cache = {}
        self.check_cache = {}
        self.fc_cache = {}
        self.domains = {}
        self.templates = {}
        self.tables = {}
        self.disabled = set()
        self.entity_infos = []
        self.source_infos = []
        self.entity_states = []
        self.source_states = []

    # -- diagnostics -------------------------------------------------------

    def error(self, code, message, doc, pointer, node=None):
        ref = _get(doc, "ref")
        line = self.mfl.line_of(doc, pointer)
        self.diags.append(Diagnostic("error", code, message, _get(ref, "rel_path"), line, node))

    # -- pipeline ----------------------------------------------------------

    def run(self, docs):
        valid = []
        for doc in docs:
            issues = list(self.ms.validate(_get(doc, "data")))
            for issue in issues:
                self.error("E102", _get(issue, "message"), doc, _get(issue, "pointer"))
            if not issues:
                valid.append(doc)

        self._declare_all(valid)
        for info in self.source_infos:
            self._build_source(info)
        for info in self.entity_infos:
            self._build_entity(info)
        for st in self.entity_states:
            self._foreign_keys(st)

        nodes = self._finish()

        self.diags.sort(key=lambda d: (d.path or "", d.line if d.line is not None else 0, d.code))
        result = CompileResult(None, self.diags)
        if result.ok:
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
                nodes=dict(sorted(nodes.items())),
            )
        return result

    # -- declarations ------------------------------------------------------

    def _folder(self, pkg, rel_dir):
        key = (pkg, rel_dir)
        if key not in self.fc_cache:
            self.fc_cache[key] = self.pc.folder_config(self.project, pkg, rel_dir)
        return self.fc_cache[key]

    def _declare_all(self, docs):
        seen_entities = set()
        for doc in docs:
            ref = _get(doc, "ref")
            pkg = _get(ref, "package")
            data = _get(doc, "data")
            for kind, registry in (("domain", self.domains), ("template", self.templates)):
                for i, item in enumerate(data.get(kind + "s") or []):
                    ptr = f"/{kind}s/{i}"
                    key = (pkg.lower(), item["name"].lower())
                    if key in registry:
                        label = f"{pkg}.{item['name']}"
                        self.error("E201", f"duplicate {kind} '{label}'", doc, ptr + "/name")
                        continue
                    registry[key] = (doc, ptr, item, pkg)
            for i, item in enumerate(data.get("entities") or []):
                ptr = f"/entities/{i}"
                uid = f"entity.{pkg}.{item['name']}"
                if uid.lower() in seen_entities:
                    self.error("E201", f"duplicate entity '{uid}'", doc, ptr + "/name", uid)
                    continue
                seen_entities.add(uid.lower())
                fc = self._folder(pkg, _get(ref, "rel_dir"))
                enabled = item["enabled"] if "enabled" in item else _fc(fc, "enabled") is not False
                if enabled:
                    self.entity_infos.append((doc, ptr, item, pkg, uid, fc))
                else:
                    self.disabled.add(uid.lower())
            for s, src in enumerate(data.get("sources") or []):
                for t, tbl in enumerate(src.get("tables") or []):
                    ptr = f"/sources/{s}/tables/{t}"
                    uid = f"source.{pkg}.{src['name']}.{tbl['name']}"
                    if uid.lower() in self.tables:
                        self.error("E201", f"duplicate source table '{uid}'", doc, ptr + "/name", uid)
                        continue
                    self.tables[uid.lower()] = None
                    self.source_infos.append((doc, ptr, src, tbl, pkg, uid))

    def _lookup(self, registry, pkg, text):
        prefix, _, name = str(text).rpartition(".")
        return registry.get(((prefix or pkg).lower(), name.lower()))

    # -- table state -------------------------------------------------------

    def _state(self, uid, name, pkg, doc, ptr, is_source, enf):
        return {
            "uid": uid, "name": name, "pkg": pkg, "doc": doc, "ptr": ptr,
            "is_source": is_source, "enf": enf, "cols": [], "by_name": {},
            "pk": None, "uks": [], "fks": [], "checks": [], "indexes": [],
            "grants": [], "node": {}, "data": None,
        }

    def _enf(self, st, value):
        return value if value not in (None, "auto") else (st["enf"] or "auto")

    def _build_source(self, info):
        doc, ptr, src, tbl, pkg, uid = info
        st = self._state(uid, tbl["name"], pkg, doc, ptr, True, None)
        st["node"] = dict(
            unique_id=uid, resource_type="source", package=pkg, name=tbl["name"],
            database=src.get("database"), schema=src.get("schema"), source_name=src["name"],
            description=tbl.get("description") or "",
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )
        for j, raw in enumerate(tbl.get("columns") or []):
            self._add_column(st, raw, doc, f"{ptr}/columns/{j}", pkg, None)
        self._primary_key(st, tbl)
        self._unique_keys(st, tbl)
        self.tables[uid.lower()] = st
        self.source_states.append(st)

    def _build_entity(self, info):
        doc, ptr, data, pkg, uid, fc = info
        name = data["name"]
        st = self._state(uid, name, pkg, doc, ptr, False, _fc(fc, "enforcement"))
        st["data"] = data
        defaults = _get(self.project, "defaults")
        schema = (data.get("schema") or _fc(fc, "schema") or _get(defaults, "schema")
                  or _get(self.target, "schema"))
        st["schema"] = schema
        tags = list(dict.fromkeys(list(_fc(fc, "tags") or []) + list(data.get("tags") or [])))
        meta = {**copy.deepcopy(_fc(fc, "meta") or {}), **copy.deepcopy(data.get("meta") or {})}
        st["node"] = dict(
            unique_id=uid, resource_type="entity", package=pkg, name=name, schema=schema,
            description=data.get("description") or "",
            subject_area=data.get("subject_area") or _fc(fc, "subject_area"),
            tags=tags, owner=data.get("owner") or _fc(fc, "owner"), meta=meta,
            physical=copy.deepcopy(data.get("physical") or {}),
            renamed_from=data.get("renamed_from"),
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )
        st["grants"] = [
            {"privilege": g.get("privilege"), "to": list(g.get("to") or [])}
            for g in data.get("grants") or []
        ]

        for j, raw in enumerate(data.get("columns") or []):
            self._add_column(st, raw, doc, f"{ptr}/columns/{j}", pkg, None)
        for k, tref in enumerate(data.get("templates") or []):
            tptr_entry = f"{ptr}/templates/{k}"
            tinfo = self._lookup(self.templates, pkg, tref)
            if tinfo is None:
                self.error("E204", f"unknown template '{tref}'", doc, tptr_entry, uid)
                continue
            tdoc, tptr, tdata, tpkg = tinfo
            for j, raw in enumerate(tdata.get("columns") or []):
                self._add_column(st, raw, tdoc, f"{tptr}/columns/{j}", tpkg, (doc, tptr_entry, tref))

        self._primary_key(st, data)
        self._unique_keys(st, data)
        self._indexes(st, data)
        self._checks(st, data)
        self.tables[uid.lower()] = st
        self.entity_states.append(st)

    # -- columns -----------------------------------------------------------

    def _parse_type(self, text):
        if text not in self.type_cache:
            try:
                lt = self.ts.parse_type(text)
                self.type_cache[text] = (lt, self.ts.format_type(lt), None)
            except self.ts.TypeParseError as e:
                self.type_cache[text] = (None, None, str(e))
        return self.type_cache[text]

    def _add_column(self, st, raw, doc, ptr, pkg, conflict):
        uid = st["uid"]
        cname = raw["name"]
        if cname.lower() in st["by_name"]:
            if conflict is None:
                self.error("E202", f"duplicate column '{cname}'", doc, ptr + "/name", uid)
            else:
                cdoc, cptr, tname = conflict
                self.error("E218", f"column '{cname}' of template '{tname}' duplicates an existing column",
                           cdoc, cptr, uid)
            return

        ddoc, dptr, ddata = doc, ptr, {}
        if "domain" in raw:
            dom = self._lookup(self.domains, pkg, raw["domain"])
            if dom is None:
                self.error("E203", f"unknown domain '{raw['domain']}'", doc, ptr + "/domain", uid)
            else:
                ddoc, dptr, ddata, _ = dom

        def pick(key):
            return raw[key] if key in raw else ddata.get(key)

        def src(key):
            return (doc, f"{ptr}/{key}") if key in raw else (ddoc, f"{dptr}/{key}")

        lt, ftype = None, None
        text = pick("type")
        if text is not None:
            lt, ftype, err = self._parse_type(text)
            if err is not None:
                tdoc, tptr = src("type")
                self.error("E205", err, tdoc, tptr, uid)

        nexplicit = pick("nullable")
        default = raw.get("default")
        if default is not None and not _DEFAULT_RE.fullmatch(str(default)):
            self.error("E215", f"invalid default {default!r} for column '{cname}'", doc, ptr + "/default", uid)
        identity = raw.get("identity") is True
        if identity and lt is not None and _get(lt, "name") not in _IDENTITY_TYPES:
            self.error("E213", f"identity column '{cname}' must be smallint, integer or bigint, not {ftype}",
                       doc, ptr + "/identity", uid)

        accepted = pick("accepted_values")
        col = {
            "name": cname, "type": ftype, "nullable": nexplicit is not False, "default": default,
            "identity": identity, "description": pick("description") or "",
            "classification": pick("classification"), "tags": list(pick("tags") or []),
            "accepted_values": None if accepted is None else list(accepted),
            "meta": copy.deepcopy(raw.get("meta") or {}), "renamed_from": raw.get("renamed_from"),
        }
        dchecks = [
            (f"ck_{st['name']}_{cname}_{n}", expr.replace("{column}", cname),
             ddoc, f"{dptr}/checks/{n - 1}", doc, f"{ptr}/domain")
            for n, expr in enumerate(ddata.get("checks") or [], 1)
        ]
        rec = {"col": col, "lt": lt, "raw": raw, "doc": doc, "ptr": ptr,
               "nexplicit": nexplicit, "nsrc": src("nullable"), "dchecks": dchecks}
        st["cols"].append(rec)
        st["by_name"][cname.lower()] = rec

    def _resolve_cols(self, st, names, label, doc, base):
        out = []
        for k, n in enumerate(names):
            rec = st["by_name"].get(str(n).lower())
            if rec is None:
                self.error("E211", f"column '{n}' of {label} does not exist", doc, f"{base}/{k}", st["uid"])
                out.append(n)
            else:
                out.append(rec["col"]["name"])
        return out

    # -- keys, indexes, checks ----------------------------------------------

    def _primary_key(self, st, data):
        doc, ptr, uid = st["doc"], st["ptr"], st["uid"]
        pk_raw = data.get("primary_key")
        flags = [r for r in st["cols"] if r["raw"].get("primary_key") is True]
        if pk_raw and flags:
            self.error("E214", "primary key declared both at entity level and with column-level primary_key",
                       doc, ptr + "/primary_key", uid)
        if pk_raw:
            long_form = isinstance(pk_raw, dict)
            spec = pk_raw if long_form else {"columns": pk_raw}
            base = f"{ptr}/primary_key" + ("/columns" if long_form else "")
            name = spec.get("name") or f"pk_{st['name']}"
            cols = self._resolve_cols(st, spec.get("columns") or [], f"primary key '{name}'", doc, base)
            st["pk"] = ({"name": name, "columns": cols, "enforcement": self._enf(st, spec.get("enforcement"))},
                        doc, ptr + "/primary_key")
        elif flags:
            st["pk"] = ({"name": f"pk_{st['name']}", "columns": [r["col"]["name"] for r in flags],
                         "enforcement": self._enf(st, None)},
                        flags[0]["doc"], flags[0]["ptr"] + "/primary_key")
        else:
            return
        for c in st["pk"][0]["columns"]:
            rec = st["by_name"].get(str(c).lower())
            if rec is None:
                continue
            if rec["nexplicit"] is True:
                ndoc, nptr = rec["nsrc"]
                self.error("E212", f"primary key column '{c}' is declared nullable", ndoc, nptr, uid)
            rec["col"]["nullable"] = False

    def _unique_keys(self, st, data):
        doc, ptr, ename = st["doc"], st["ptr"], st["name"]
        for u, uk in enumerate(data.get("unique_keys") or []):
            base = f"{ptr}/unique_keys/{u}"
            raw_names = uk.get("columns") or []
            label = uk.get("name") or "_".join(["uq", ename, *map(str, raw_names)])
            cols = self._resolve_cols(st, raw_names, f"unique key '{label}'", doc, base + "/columns")
            name = uk.get("name") or "_".join(["uq", ename, *map(str, cols)])
            st["uks"].append(({"name": name, "columns": cols, "enforcement": self._enf(st, uk.get("enforcement"))},
                              doc, base))
        for r in st["cols"]:
            if r["raw"].get("unique") is True:
                cname = r["col"]["name"]
                st["uks"].append(({"name": f"uq_{ename}_{cname}", "columns": [cname],
                                   "enforcement": self._enf(st, None)},
                                  r["doc"], r["ptr"] + "/unique"))

    def _indexes(self, st, data):
        doc, ptr, ename = st["doc"], st["ptr"], st["name"]
        for x, ix in enumerate(data.get("indexes") or []):
            base = f"{ptr}/indexes/{x}"
            raw_names = ix.get("columns") or []
            label = ix.get("name") or "_".join(["ix", ename, *map(str, raw_names)])
            cols = self._resolve_cols(st, raw_names, f"index '{label}'", doc, base + "/columns")
            name = ix.get("name") or "_".join(["ix", ename, *map(str, cols)])
            st["indexes"].append(({"name": name, "columns": cols, "unique": ix.get("unique") is True}, doc, base))

    def _checks(self, st, data):
        doc, ptr = st["doc"], st["ptr"]
        n = 0
        for c, ck in enumerate(data.get("checks") or []):
            base = f"{ptr}/checks/{c}"
            name = ck.get("name")
            if not name:
                n += 1
                name = f"ck_{st['name']}_{n}"
            expr = ck.get("expression")
            self._check_expr(st, expr, name, doc, base + "/expression")
            st["checks"].append(({"name": name, "expression": expr,
                                  "enforcement": self._enf(st, ck.get("enforcement"))}, doc, base))
        for r in st["cols"]:
            for name, expr, edoc, eptr, cdoc, cptr in r["dchecks"]:
                self._check_expr(st, expr, name, edoc, eptr)
                st["checks"].append(({"name": name, "expression": expr,
                                      "enforcement": self._enf(st, None)}, cdoc, cptr))

    def _check_expr(self, st, expr, name, doc, ptr):
        res = self.check_cache.get(expr)
        if res is None:
            try:
                tree = sqlglot.parse_one(expr)
                res = ([c.name for c in tree.find_all(exp.Column)], None)
            except SqlglotError as e:
                res = ([], str(e).split("\n")[0])
            self.check_cache[expr] = res
        names, err = res
        if err is not None:
            self.error("E216", f"check '{name}' does not parse: {err}", doc, ptr, st["uid"])
        for col in dict.fromkeys(names):
            if col.lower() not in st["by_name"]:
                self.error("E211", f"column '{col}' of check '{name}' does not exist", doc, ptr, st["uid"])

    # -- foreign keys --------------------------------------------------------

    def _resolve_ref(self, st, text, doc, ptr):
        m = _REF_RE.match(str(text))
        key = None
        if m and m.group(1) == "ref":
            key = (f"entity.{st['pkg']}.{m.group(3)}" if m.group(5) is None
                   else f"entity.{m.group(3)}.{m.group(5)}")
        elif m and m.group(5) is not None:
            key = f"source.{st['pkg']}.{m.group(3)}.{m.group(5)}"
        lkey = (key or "").lower()
        if lkey in self.disabled:
            self.error("E207", f"reference to disabled entity {text}", doc, ptr, st["uid"])
            return None
        tgt = self.tables.get(lkey)
        if tgt is None:
            self.error("E206", f"unresolved reference {text}", doc, ptr, st["uid"])
        return tgt

    def _fk_name(self, st, tgt, counts, given):
        if tgt is None:
            return given or f"fk_{st['name']}"
        key = tgt["uid"].lower()
        n = counts[key] = counts.get(key, 0) + 1
        return given or f"fk_{st['name']}_{tgt['name']}" + (f"_{n}" if n > 1 else "")

    def _foreign_keys(self, st):
        data, doc, ptr = st["data"], st["doc"], st["ptr"]
        counts = {}
        for k, fk in enumerate(data.get("foreign_keys") or []):
            base = f"{ptr}/foreign_keys/{k}"
            tgt = self._resolve_ref(st, fk.get("references"), doc, base + "/references")
            fkname = self._fk_name(st, tgt, counts, fk.get("name"))
            cols = self._resolve_cols(st, fk.get("columns") or [], f"foreign key '{fkname}'", doc,
                                      base + "/columns")
            if tgt is not None:
                self._add_fk(st, fk, fkname, cols, fk.get("referenced_columns"), tgt, doc, base)
        for r in st["cols"]:
            if r["raw"].get("references") is None:
                continue
            rptr = r["ptr"] + "/references"
            tgt = self._resolve_ref(st, r["raw"]["references"], r["doc"], rptr)
            if tgt is None:
                continue
            fkname = self._fk_name(st, tgt, counts, None)
            pkcols = tgt["pk"][0]["columns"] if tgt["pk"] else []
            if len(pkcols) != 1:
                self.error("E219", f"column '{r['col']['name']}' references {tgt['uid']}, whose primary key "
                                   f"is not exactly one column", r["doc"], rptr, st["uid"])
                continue
            self._add_fk(st, {}, fkname, [r["col"]["name"]], pkcols, tgt, r["doc"], rptr)

    def _add_fk(self, st, fk, fkname, cols, refcols_raw, tgt, doc, eptr):
        uid = st["uid"]
        label = f"foreign key '{fkname}'"
        no_cols = tgt["is_source"] and not tgt["cols"]
        if no_cols and refcols_raw is None:
            self.error("E208", f"{label} must list referenced_columns: {tgt['uid']} declares no columns",
                       doc, eptr, uid)
            return
        pk = tgt["pk"][0]["columns"] if tgt["pk"] else None
        refcols = list(pk or []) if refcols_raw is None else list(refcols_raw)
        if not no_cols:
            keys = ([pk] if pk else []) + [u[0]["columns"] for u in tgt["uks"]]
            low = _low(refcols)
            match = next((kc for kc in keys if _low(kc) == low), None)
            if match is None:
                shown = ", ".join(map(str, refcols))
                self.error("E208", f"referenced columns ({shown}) of {label} are not the primary key or a "
                                   f"unique key of {tgt['uid']}", doc, eptr, uid)
            else:
                refcols = list(match)
            for c, p in zip(cols, refcols):
                crec = st["by_name"].get(str(c).lower())
                prec = tgt["by_name"].get(str(p).lower())
                if (crec and prec and crec["lt"] is not None and prec["lt"] is not None
                        and not self.ts.fk_compatible(crec["lt"], prec["lt"])):
                    self.error("E210", f"{label}: column {st['name']}.{c} ({crec['col']['type']}) is not "
                                       f"compatible with {tgt['name']}.{p} ({prec['col']['type']})",
                               doc, eptr, uid)
        if len(cols) != len(refcols):
            self.error("E209", f"{label} has {len(cols)} columns but {len(refcols)} referenced columns",
                       doc, eptr, uid)

        cset = set(_low(cols))
        own = ([st["pk"][0]["columns"]] if st["pk"] else []) + [u[0]["columns"] for u in st["uks"]]
        one = any(set(_low(kc)) == cset for kc in own)
        optional = any(st["by_name"][c]["col"]["nullable"] for c in _low(cols) if c in st["by_name"])
        st["fks"].append(({
            "name": fkname, "columns": list(cols), "ref_unique_id": tgt["uid"],
            "referenced_columns": refcols,
            "on_delete": fk.get("on_delete") or "no_action",
            "on_update": fk.get("on_update") or "no_action",
            "cardinality": fk.get("cardinality") or ("one_to_one" if one else "many_to_one"),
            "optional": fk["optional"] if "optional" in fk else optional,
            "enforcement": self._enf(st, fk.get("enforcement")),
        }, doc, eptr))

    # -- finishing -----------------------------------------------------------

    def _node(self, st):
        mt = self.mt
        return mt.Node(
            **st["node"],
            columns=[mt.Column(**r["col"]) for r in st["cols"]],
            primary_key=mt.KeyConstraint(**st["pk"][0]) if st["pk"] else None,
            unique_keys=[mt.KeyConstraint(**f) for f, _, _ in st["uks"]],
            foreign_keys=[mt.ForeignKey(**f) for f, _, _ in st["fks"]],
            checks=[mt.Check(**f) for f, _, _ in st["checks"]],
            indexes=[mt.Index(**f) for f, _, _ in st["indexes"]],
            grants=[mt.Grant(**g) for g in st["grants"]],
        )

    def _finish(self):
        nodes = {}
        relations = set()
        names = set()
        for st in self.entity_states:
            node = self._node(st)
            rk = self.mt.relation_key(node)
            if rk in relations:
                self.error("E201", f"duplicate relation '{rk}'", st["doc"], st["ptr"] + "/name", st["uid"])
            relations.add(rk)
            constraints = ([st["pk"]] if st["pk"] else []) + st["uks"] + st["fks"] + st["checks"] + st["indexes"]
            for fields, cdoc, cptr in constraints:
                key = (str(st["schema"]).lower(), str(fields["name"]).lower())
                if key in names:
                    self.error("E217", f"duplicate constraint name '{fields['name']}' in schema "
                                       f"'{st['schema']}'", cdoc, cptr, st["uid"])
                names.add(key)
            nodes[st["uid"]] = node
        for st in self.source_states:
            nodes[st["uid"]] = self._node(st)
        return nodes
