"""Model compiler: turns a project's RawDocuments into one validated Manifest."""
import dataclasses
import importlib.util
import os
import re
import sys
from typing import Any, Optional

import sqlglot
from sqlglot import exp


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _get(obj, key, default=None):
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
            return d
        d = parent


def _load_dep(repo_root, slug, modname):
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
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == real:
            return existing
    if is_pkg:
        spec = importlib.util.spec_from_file_location(
            modname, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


_DEFAULT_RE = re.compile(
    r"(?:[+-]?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date)",
    re.IGNORECASE,
)
_REF1 = re.compile(r"""ref\(\s*(['"])([^'"]*)\1\s*\)""")
_REF2 = re.compile(r"""ref\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)""")
_SRC = re.compile(r"""source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)""")
_INT_TYPES = ("smallint", "integer", "bigint")


# ---------------------------------------------------------------------------
# public types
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
# compiler
# ---------------------------------------------------------------------------

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.mt = _load_dep(repo_root, "manifest-types", "manifest_types")
        self.mfl = _load_dep(repo_root, "model-file-loader", "model_file_loader")
        self.ms = _load_dep(repo_root, "model-schema", "model_schema")
        self.pc = _load_dep(repo_root, "project-config", "project_config")
        self.ts = _load_dep(repo_root, "type-system", "type_system")
        self.project = project
        self.target = target
        self.diags = []
        self.domains = {}
        self.templates = {}
        self.nodes = {}
        self.records = []

    # -- diagnostics --------------------------------------------------------
    def err(self, code, message, doc, ptr, node=None):
        path = _get(_get(doc, "ref"), "rel_path")
        line = self.mfl.line_of(doc, ptr)
        self.diags.append(Diagnostic("error", code, message, path, line, node))

    # -- pipeline -----------------------------------------------------------
    def run(self, docs):
        valid = []
        for doc in docs:
            issues = self.ms.validate(_get(doc, "data"))
            for issue in issues:
                self.err("E102", _get(issue, "message"), doc, _get(issue, "pointer"))
            if not issues:
                valid.append(doc)

        self.collect(valid)

        for r in self.records:
            if r["kind"] == "entity":
                self.build_entity(r)
            else:
                self.build_source(r)

        enabled = [r for r in self.records if r["kind"] == "entity" and r["enabled"]]
        for r in enabled:
            self.build_fks(r)

        self.check_names(enabled)
        self.check_relations(enabled)

        diags = sorted(
            self.diags,
            key=lambda d: (d.path or "", d.line if d.line is not None else 0, d.code),
        )
        if any(d.severity == "error" for d in diags):
            return CompileResult(None, diags)

        built = {r["uid"]: r["node"] for r in self.records if r["node"] is not None}
        defaults = _get(self.project, "defaults") or {}
        manifest = self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=_get(self.project, "name"),
            target_name=_get(self.target, "target_name"),
            adapter_type=_get(self.target, "type"),
            defaults={
                "enforcement": defaults["enforcement"],
                "strict_constraints": defaults["strict_constraints"],
                "constraint_validation": defaults["constraint_validation"],
            },
            nodes={uid: built[uid] for uid in sorted(built)},
        )
        return CompileResult(manifest, diags)

    # -- collection ---------------------------------------------------------
    def collect(self, docs):
        for doc in docs:
            pkg = _get(_get(doc, "ref"), "package")
            data = _get(doc, "data")
            for kind, table in (("domains", self.domains), ("templates", self.templates)):
                for i, d in enumerate(data.get(kind) or []):
                    ptr = f"/{kind}/{i}"
                    key = (pkg.lower(), d["name"].lower())
                    if key in table:
                        self.err("E201", f"duplicate {kind[:-1]} {pkg}.{d['name']}", doc, ptr + "/name")
                    else:
                        table[key] = (doc, ptr, d, pkg)
            for i, e in enumerate(data.get("entities") or []):
                ptr = f"/entities/{i}"
                uid = f"entity.{pkg}.{e['name']}"
                if uid.lower() in self.nodes:
                    self.err("E201", f"duplicate unique id {uid}", doc, ptr + "/name", uid)
                    continue
                r = {"kind": "entity", "doc": doc, "ptr": ptr, "data": e, "pkg": pkg,
                     "uid": uid, "name": e["name"], "enabled": True, "node": None}
                self.nodes[uid.lower()] = r
                self.records.append(r)
            for si, s in enumerate(data.get("sources") or []):
                for ti, t in enumerate(s.get("tables") or []):
                    ptr = f"/sources/{si}/tables/{ti}"
                    uid = f"source.{pkg}.{s['name']}.{t['name']}"
                    if uid.lower() in self.nodes:
                        self.err("E201", f"duplicate unique id {uid}", doc, ptr + "/name", uid)
                        continue
                    r = {"kind": "source", "doc": doc, "ptr": ptr, "data": t, "src": s,
                         "pkg": pkg, "uid": uid, "name": t["name"], "enabled": True,
                         "node": None}
                    self.nodes[uid.lower()] = r
                    self.records.append(r)

    @staticmethod
    def resolve(table, name, pkg):
        if "." in name:
            p, n = name.split(".", 1)
        else:
            p, n = pkg, name
        return table.get((p.lower(), n.lower()))

    @staticmethod
    def _enf(r, v):
        if v not in (None, "auto"):
            return v
        return r.get("fenf") or "auto"

    # -- columns ------------------------------------------------------------
    def make_col(self, c, doc, ptr, pkg, owner, uid, dom_checks):
        merged = dict(c)
        type_doc, type_ptr = doc, ptr + "/type"
        dname = c.get("domain")
        if dname is not None:
            d = self.resolve(self.domains, dname, pkg)
            if d is None:
                self.err("E203", f"unknown domain {dname}", doc, ptr + "/domain", uid)
            else:
                ddoc, dptr, dd, _ = d
                for k in ("type", "nullable", "description", "classification", "tags",
                          "accepted_values"):
                    if k not in c:
                        merged[k] = dd.get(k)
                if "type" not in c:
                    type_doc, type_ptr = ddoc, dptr + "/type"
                for n, expr in enumerate(dd.get("checks") or [], 1):
                    dom_checks.append((
                        f"ck_{owner}_{c['name']}_{n}",
                        expr.replace("{column}", c["name"]),
                        ddoc, f"{dptr}/checks/{n - 1}",
                    ))
        lt = None
        ctype = merged.get("type")
        if ctype is not None:
            try:
                lt = self.ts.parse_type(ctype)
                ctype = self.ts.format_type(lt)
            except self.ts.TypeParseError as ex:
                lt = None
                self.err("E205", str(ex), type_doc, type_ptr, uid)
        default = merged.get("default")
        if default is not None and not _DEFAULT_RE.fullmatch(str(default)):
            self.err("E215", f"column {c['name']}: invalid default {default!r}", doc,
                     ptr + "/default", uid)
        if merged.get("identity") and lt is not None and _get(lt, "name") not in _INT_TYPES:
            self.err("E213", f"column {c['name']}: identity requires smallint, integer or "
                             f"bigint, not {ctype}", doc, ptr + "/identity", uid)
        nullable = merged.get("nullable")
        nullable = True if nullable is None else bool(nullable)
        accepted = merged.get("accepted_values")
        col = self.mt.Column(
            name=c["name"], type=ctype, nullable=nullable, default=default,
            identity=bool(merged.get("identity")),
            description=merged.get("description") or "",
            classification=merged.get("classification"),
            tags=list(merged.get("tags") or []),
            accepted_values=list(accepted) if accepted is not None else None,
            meta=dict(c.get("meta") or {}),
            renamed_from=c.get("renamed_from"),
        )
        return {"col": col, "lt": lt, "raw": c, "doc": doc, "ptr": ptr, "pkg": pkg,
                "name": c["name"], "type": ctype, "nullable": nullable}

    def dup_columns(self, cols, uid):
        seen = set()
        for en in cols:
            k = en["name"].lower()
            if k in seen:
                self.err("E202", f"duplicate column {en['name']}", en["doc"], en["ptr"] + "/name", uid)
            seen.add(k)

    @staticmethod
    def column_map(cols):
        cmap = {}
        for en in cols:
            cmap.setdefault(en["name"].lower(), en)
        return cmap

    @staticmethod
    def _spell(names, cmap):
        out = []
        for n in names:
            en = cmap.get(str(n).lower())
            out.append(en["name"] if en is not None else n)
        return out

    def _missing(self, names, cmap, label, doc, ptr, uid, strict):
        if not strict:
            return
        for i, n in enumerate(names):
            if str(n).lower() not in cmap:
                self.err("E211", f"column {n} in {label} does not exist", doc, f"{ptr}/{i}", uid)

    # -- keys ---------------------------------------------------------------
    def build_keys(self, r, cols, cmap, strict):
        mt = self.mt
        data, doc, ptr, uid, owner = r["data"], r["doc"], r["ptr"], r["uid"], r["name"]
        cnames = []
        pk = None
        pk_cols = None
        pk_raw = data.get("primary_key")
        flags = [en for en in cols if en["raw"].get("primary_key") is True]
        pk_ptr = ptr + "/primary_key"
        if pk_raw:
            if flags:
                self.err("E214", f"{owner}: primary key declared both on the entity and on "
                                 f"columns", doc, pk_ptr, uid)
            if isinstance(pk_raw, dict):
                names = pk_raw.get("columns") or []
                cptr = pk_ptr + "/columns"
                name = pk_raw.get("name") or f"pk_{owner}"
                penf = pk_raw.get("enforcement")
            else:
                names, cptr, name, penf = pk_raw, pk_ptr, f"pk_{owner}", None
            self._missing(names, cmap, name, doc, cptr, uid, strict)
            pk_cols = self._spell(names, cmap)
            pk = mt.KeyConstraint(name=name, columns=list(pk_cols), enforcement=self._enf(r, penf))
            cnames.append((name, doc, pk_ptr))
        elif flags:
            name = f"pk_{owner}"
            pk_cols = [en["name"] for en in flags]
            pk = mt.KeyConstraint(name=name, columns=list(pk_cols), enforcement=self._enf(r, None))
            cnames.append((name, flags[0]["doc"], flags[0]["ptr"] + "/primary_key"))
        if pk_cols is not None:
            for cn in pk_cols:
                en = cmap.get(str(cn).lower())
                if en is not None:
                    en["nullable"] = False
                    setattr(en["col"], "nullable", False)
                    if en["raw"].get("nullable") is True:
                        self.err("E212", f"primary key column {en['name']} is declared nullable",
                                 en["doc"], en["ptr"] + "/nullable", uid)

        uks = []
        uk_cols = []
        for i, u in enumerate(data.get("unique_keys") or []):
            uptr = f"{ptr}/unique_keys/{i}"
            names = u.get("columns") or []
            spelled = self._spell(names, cmap)
            name = u.get("name") or "uq_%s_%s" % (owner, "_".join(str(x) for x in spelled))
            self._missing(names, cmap, name, doc, uptr + "/columns", uid, strict)
            uks.append(mt.KeyConstraint(name=name, columns=list(spelled),
                                        enforcement=self._enf(r, u.get("enforcement"))))
            uk_cols.append(spelled)
            cnames.append((name, doc, uptr))
        for en in cols:
            if en["raw"].get("unique") is True:
                name = f"uq_{owner}_{en['name']}"
                uks.append(mt.KeyConstraint(name=name, columns=[en["name"]],
                                            enforcement=self._enf(r, None)))
                uk_cols.append([en["name"]])
                cnames.append((name, en["doc"], en["ptr"] + "/unique"))
        r["pk_cols"] = pk_cols
        r["uk_cols"] = uk_cols
        return pk, uks, cnames

    # -- entities -----------------------------------------------------------
    def build_entity(self, r):
        mt = self.mt
        e, doc, ptr, pkg, uid, owner = r["data"], r["doc"], r["ptr"], r["pkg"], r["uid"], r["name"]
        fc = self.pc.folder_config(self.project, pkg, _get(_get(doc, "ref"), "rel_dir"))

        def fget(k):
            v = _get(fc, k)
            return _get(fc, "+" + k) if v is None else v

        enabled = e.get("enabled")
        if enabled is None:
            fe = fget("enabled")
            enabled = True if fe is None else bool(fe)
        r["enabled"] = bool(enabled)
        if not r["enabled"]:
            return
        r["fenf"] = fget("enforcement")

        defaults = _get(self.project, "defaults") or {}
        schema = (e.get("schema") or fget("schema") or defaults.get("schema")
                  or _get(self.target, "schema"))
        tags = []
        for t in list(fget("tags") or []) + list(e.get("tags") or []):
            if t not in tags:
                tags.append(t)
        subject_area = e.get("subject_area")
        if subject_area is None:
            subject_area = fget("subject_area")
        owner_v = e.get("owner")
        if owner_v is None:
            owner_v = fget("owner")
        meta = dict(fget("meta") or {})
        meta.update(e.get("meta") or {})

        dom_checks = []
        cols = []
        existing = set()
        for i, c in enumerate(e.get("columns") or []):
            cols.append(self.make_col(c, doc, f"{ptr}/columns/{i}", pkg, owner, uid, dom_checks))
            existing.add(c["name"].lower())
        for j, tname in enumerate(e.get("templates") or []):
            tptr_ent = f"{ptr}/templates/{j}"
            t = self.resolve(self.templates, tname, pkg)
            if t is None:
                self.err("E204", f"unknown template {tname}", doc, tptr_ent, uid)
                continue
            tdoc, tptr, tdata, tpkg = t
            for k, tc in enumerate(tdata.get("columns") or []):
                if tc["name"].lower() in existing:
                    self.err("E218", f"template {tname} column {tc['name']} duplicates an "
                                     f"existing column", doc, tptr_ent, uid)
                    continue
                cols.append(self.make_col(tc, tdoc, f"{tptr}/columns/{k}", tpkg, owner, uid,
                                          dom_checks))
                existing.add(tc["name"].lower())
        self.dup_columns(cols, uid)
        cmap = self.column_map(cols)

        pk, uks, cnames = self.build_keys(r, cols, cmap, True)

        indexes = []
        for i, ix in enumerate(e.get("indexes") or []):
            iptr = f"{ptr}/indexes/{i}"
            names = ix.get("columns") or []
            spelled = self._spell(names, cmap)
            name = ix.get("name") or "ix_%s_%s" % (owner, "_".join(str(x) for x in spelled))
            self._missing(names, cmap, name, doc, iptr + "/columns", uid, True)
            indexes.append(mt.Index(name=name, columns=list(spelled), unique=bool(ix.get("unique"))))
            cnames.append((name, doc, iptr))

        specs = []
        n = 0
        for i, ck in enumerate(e.get("checks") or []):
            cptr = f"{ptr}/checks/{i}"
            name = ck.get("name")
            if not name:
                n += 1
                name = f"ck_{owner}_{n}"
            specs.append((name, ck["expression"], ck.get("enforcement"), doc,
                          cptr + "/expression", cptr))
        for name, expr, ddoc, dptr in dom_checks:
            specs.append((name, expr, None, ddoc, dptr, dptr))
        checks = []
        for name, expr, cenf, cdoc, eptr, cptr in specs:
            self.check_expr(expr, name, cmap, cdoc, eptr, uid)
            checks.append(mt.Check(name=name, expression=expr, enforcement=self._enf(r, cenf)))
            cnames.append((name, cdoc, cptr))

        grants = [mt.Grant(privilege=g.get("privilege"), to=list(g.get("to") or []))
                  for g in e.get("grants") or []]
        fks = []
        r["fks"] = fks
        r["cols"] = cols
        r["cmap"] = cmap
        r["cnames"] = cnames
        r["schema"] = schema
        r["node"] = mt.Node(
            unique_id=uid, resource_type="entity", package=pkg, name=owner,
            database=None, schema=schema, source_name=None,
            description=e.get("description") or "", subject_area=subject_area,
            tags=tags, owner=owner_v, meta=meta,
            columns=[en["col"] for en in cols], primary_key=pk, unique_keys=uks,
            foreign_keys=fks, checks=checks, indexes=indexes,
            physical=dict(e.get("physical") or {}), grants=grants,
            renamed_from=e.get("renamed_from"),
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )

    def check_expr(self, expr, name, cmap, doc, ptr, uid):
        try:
            tree = sqlglot.parse_one(expr)
        except Exception as ex:
            self.err("E216", f"check {name}: cannot parse {expr!r}: {ex}", doc, ptr, uid)
            return
        for col in tree.find_all(exp.Column):
            if col.name.lower() not in cmap:
                self.err("E211", f"column {col.name} in check {name} does not exist", doc, ptr, uid)

    # -- sources ------------------------------------------------------------
    def build_source(self, r):
        mt = self.mt
        t, s, doc, ptr, pkg, uid = r["data"], r["src"], r["doc"], r["ptr"], r["pkg"], r["uid"]
        cols = []
        for i, c in enumerate(t.get("columns") or []):
            cols.append(self.make_col(c, doc, f"{ptr}/columns/{i}", pkg, r["name"], uid, []))
        self.dup_columns(cols, uid)
        cmap = self.column_map(cols)
        r["cols"] = cols
        r["cmap"] = cmap
        pk, uks, _ = self.build_keys(r, cols, cmap, bool(cols))
        r["node"] = mt.Node(
            unique_id=uid, resource_type="source", package=pkg, name=r["name"],
            database=s.get("database"), schema=s.get("schema"), source_name=s["name"],
            description=t.get("description") or "",
            columns=[en["col"] for en in cols], primary_key=pk, unique_keys=uks,
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )

    # -- foreign keys -------------------------------------------------------
    def resolve_ref(self, text, pkg, doc, ptr, uid):
        s = str(text).strip()
        key = None
        m = _REF1.fullmatch(s)
        if m:
            key = f"entity.{pkg}.{m.group(2)}"
        else:
            m = _REF2.fullmatch(s)
            if m:
                key = f"entity.{m.group(2)}.{m.group(4)}"
            else:
                m = _SRC.fullmatch(s)
                if m:
                    key = f"source.{pkg}.{m.group(2)}.{m.group(4)}"
        rec = self.nodes.get(key.lower()) if key is not None else None
        if rec is None:
            self.err("E206", f"unresolved reference {text}", doc, ptr, uid)
            return None
        if not rec["enabled"]:
            self.err("E207", f"reference {text} names disabled entity {rec['uid']}", doc, ptr, uid)
            return None
        return rec

    def build_fks(self, r):
        mt = self.mt
        e, doc, ptr, pkg, uid, owner = r["data"], r["doc"], r["ptr"], r["pkg"], r["uid"], r["name"]
        cmap = r["cmap"]
        specs = []
        for i, fk in enumerate(e.get("foreign_keys") or []):
            specs.append((fk, doc, f"{ptr}/foreign_keys/{i}", pkg, None))
        for en in r["cols"]:
            if en["raw"].get("references") is not None:
                specs.append(({"columns": [en["name"]], "references": en["raw"]["references"]},
                              en["doc"], en["ptr"], en["pkg"], en))
        counts = {}
        child_keys = []
        if r["pk_cols"] is not None:
            child_keys.append({str(x).lower() for x in r["pk_cols"]})
        child_keys.extend({str(x).lower() for x in k} for k in r["uk_cols"])

        for raw, fdoc, fptr, fpkg, en in specs:
            ref_ptr = fptr + "/references"
            text = raw["references"]
            tgt = self.resolve_ref(text, fpkg, fdoc, ref_ptr, uid)
            names = raw.get("columns") or []
            child = self._spell(names, cmap)
            if tgt is None:
                self._missing(names, cmap, raw.get("name") or f"foreign key {text}", fdoc,
                              fptr + "/columns", uid, en is None)
                continue
            tkey = tgt["uid"].lower()
            counts[tkey] = counts.get(tkey, 0) + 1
            name = raw.get("name")
            if not name:
                name = f"fk_{owner}_{tgt['name']}"
                if counts[tkey] > 1:
                    name += f"_{counts[tkey]}"
            if en is None:
                self._missing(names, cmap, name, fdoc, fptr + "/columns", uid, True)

            tpk = tgt["pk_cols"]
            no_cols = tgt["kind"] == "source" and not tgt["cols"]
            if en is not None:
                if tpk is None or len(tpk) != 1:
                    self.err("E219", f"foreign key {name}: {tgt['uid']} has no single-column "
                                     f"primary key", fdoc, ref_ptr, uid)
                    continue
                rc = list(tpk)
            else:
                given = raw.get("referenced_columns")
                if no_cols:
                    if given is None:
                        self.err("E208", f"foreign key {name}: referenced_columns must be given "
                                         f"for {tgt['uid']}", fdoc, ref_ptr, uid)
                        rc = None
                    else:
                        rc = list(given)
                else:
                    rc_raw = list(given) if given is not None else list(tpk or [])
                    keys = ([tpk] if tpk is not None else []) + list(tgt["uk_cols"])
                    low = [str(x).lower() for x in rc_raw]
                    match = None
                    for k in keys:
                        if [str(x).lower() for x in k] == low:
                            match = k
                            break
                    if match is None:
                        self.err("E208", f"foreign key {name}: referenced columns {rc_raw} are "
                                         f"not a primary or unique key of {tgt['uid']}",
                                 fdoc, ref_ptr, uid)
                        rc = rc_raw
                    else:
                        rc = list(match)
                if rc is not None and len(rc) != len(child):
                    self.err("E209", f"foreign key {name}: {len(child)} columns but "
                                     f"{len(rc)} referenced columns", fdoc, ref_ptr, uid)
            if rc is None:
                rc = []
            if not no_cols and len(rc) == len(child):
                for cn, pn in zip(child, rc):
                    cen = cmap.get(str(cn).lower())
                    pen = tgt["cmap"].get(str(pn).lower())
                    if cen is None or pen is None or cen["lt"] is None or pen["lt"] is None:
                        continue
                    if not self.ts.fk_compatible(cen["lt"], pen["lt"]):
                        self.err("E210", f"foreign key {name}: column {cen['name']} "
                                         f"({cen['type']}) is not compatible with "
                                         f"{tgt['uid']}.{pen['name']} ({pen['type']})",
                                 fdoc, ref_ptr, uid)
            cset = {str(x).lower() for x in child}
            cardinality = raw.get("cardinality") or (
                "one_to_one" if cset in child_keys else "many_to_one")
            optional = raw.get("optional")
            if optional is None:
                optional = any(cmap[str(x).lower()]["nullable"] for x in child
                               if str(x).lower() in cmap)
            r["fks"].append(mt.ForeignKey(
                name=name, columns=list(child), ref_unique_id=tgt["uid"],
                referenced_columns=list(rc),
                on_delete=raw.get("on_delete") or "no_action",
                on_update=raw.get("on_update") or "no_action",
                cardinality=cardinality, optional=bool(optional),
                enforcement=self._enf(r, raw.get("enforcement")),
            ))
            r["cnames"].append((name, fdoc, fptr))

    # -- cross-entity checks ------------------------------------------------
    def check_names(self, enabled):
        seen = set()
        for r in enabled:
            schema = str(r["schema"] or "").lower()
            for name, cdoc, cptr in r["cnames"]:
                k = (schema, str(name).lower())
                if k in seen:
                    self.err("E217", f"constraint name {name} is already used in schema "
                                     f"{r['schema']}", cdoc, cptr, r["uid"])
                else:
                    seen.add(k)

    def check_relations(self, enabled):
        seen = {}
        for r in enabled:
            k = self.mt.relation_key(r["node"])
            if k in seen:
                self.err("E201", f"entity {r['uid']} has the same relation as {seen[k]}",
                         r["doc"], r["ptr"] + "/name", r["uid"])
            else:
                seen[k] = r["uid"]


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------

def compile_documents(docs, project, target, *, repo_root=None):
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root=None):
    mfl = _load_dep(repo_root, "model-file-loader", "model_file_loader")
    try:
        docs = mfl.load_all(project, target=target, repo_root=repo_root)
    except mfl.LoadError as ex:
        d = Diagnostic("error", "E101", str(_get(ex, "message")), _get(ex, "path"),
                       _get(ex, "line"), None)
        return CompileResult(None, [d])
    return compile_documents(docs, project, target, repo_root=repo_root)
