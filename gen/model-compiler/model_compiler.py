"""Model compiler: turns a project's RawDocuments into one validated Manifest."""
from __future__ import annotations

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, List, Optional

import sqlglot
import sqlglot.errors
from sqlglot import exp


# ---------------------------------------------------------------------------
# Dependency loading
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
            return None
        d = parent


def _dep_dir(slug, repo_root):
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            return cand
    return os.path.join(_tool_root(), "gen", slug)


def _load_dep(slug, modname, repo_root):
    d = _dep_dir(slug, repo_root)
    path = os.path.join(d, modname + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(d, modname, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(modname)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


class _Deps:
    def __init__(self, repo_root):
        self.mt = _load_dep("manifest-types", "manifest_types", repo_root)
        self.mfl = _load_dep("model-file-loader", "model_file_loader", repo_root)
        self.ms = _load_dep("model-schema", "model_schema", repo_root)
        self.pc = _load_dep("project-config", "project_config", repo_root)
        self.ts = _load_dep("type-system", "type_system", repo_root)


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
        return f"{self.path}:{self.line}: {self.severity} {self.code}: {self.message}"


@dataclass
class CompileResult:
    manifest: Any = None
    diagnostics: List[Diagnostic] = field(default_factory=list)

    @property
    def ok(self):
        return not any(d.severity == "error" for d in self.diagnostics)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_DEFAULT_RE = re.compile(
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
    r"|'(?:[^']|'')*'"
    r"|true|false|null|current_timestamp|current_date",
    re.IGNORECASE,
)

_REF_RE = re.compile(
    r"""\s*ref\(\s*(['"])([^'"]*)\1\s*(?:,\s*(['"])([^'"]*)\3\s*)?\)\s*"""
)
_SRC_RE = re.compile(
    r"""\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*"""
)

_IDENTITY_TYPES = ("smallint", "integer", "bigint")


def _parse_ref(text):
    m = _REF_RE.fullmatch(text)
    if m:
        if m.group(3) is None:
            return ("entity", None, m.group(2))
        return ("entity", m.group(2), m.group(4))
    m = _SRC_RE.fullmatch(text)
    if m:
        return ("source", m.group(2), m.group(4))
    return None


def _valid_default(value):
    text = value if isinstance(value, str) else str(value)
    return _DEFAULT_RE.fullmatch(text) is not None


def _resolve_named(registry, ref, pkg):
    if "." in ref:
        p, n = ref.split(".", 1)
    else:
        p, n = pkg, ref
    return registry.get((p.lower(), n.lower()))


def _enf(value, default):
    return default if value in (None, "auto") else value


def _fcv(fc, key):
    v = _get(fc, key)
    if v is None:
        v = _get(fc, "+" + key)
    return v


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------

class _Compiler:
    def __init__(self, docs, project, target, deps):
        self.docs = list(docs)
        self.project = project
        self.target = target
        self.deps = deps
        self.mt = deps.mt
        self.diags = []
        self.type_cache = {}
        self.compat_cache = {}
        self.fc_cache = {}
        self.entities = {}
        self.entity_list = []
        self.domains = {}
        self.templates = {}
        self.source_list = []
        self.source_keys = set()
        self.builds = {}
        self.entity_builds = []

    # -- diagnostics -------------------------------------------------------
    def _err(self, code, message, doc, pointer, node=None):
        path = _get(_get(doc, "ref"), "rel_path")
        line = self.deps.mfl.line_of(doc, pointer)
        self.diags.append(Diagnostic("error", code, message, path, line, node))

    # -- cached dependency calls ------------------------------------------
    def _folder(self, doc):
        ref = _get(doc, "ref")
        k = (_get(ref, "package"), _get(ref, "rel_dir"))
        if k not in self.fc_cache:
            self.fc_cache[k] = self.deps.pc.folder_config(self.project, k[0], k[1])
        return self.fc_cache[k]

    def _parse_type(self, text):
        if text not in self.type_cache:
            try:
                lt = self.deps.ts.parse_type(text)
                self.type_cache[text] = (lt, self.deps.ts.format_type(lt), None)
            except self.deps.ts.TypeParseError as e:
                self.type_cache[text] = (None, None, str(e))
        return self.type_cache[text]

    def _compat(self, child, parent):
        k = (child, parent)
        if k not in self.compat_cache:
            self.compat_cache[k] = bool(self.deps.ts.fk_compatible(child, parent))
        return self.compat_cache[k]

    # -- phases ------------------------------------------------------------
    def run(self):
        good = []
        for doc in self.docs:
            issues = self.deps.ms.validate(_get(doc, "data"))
            for iss in issues:
                self._err("E102", _get(iss, "message"), doc, _get(iss, "pointer"))
            if not issues:
                good.append(doc)
        self._register(good)
        for entry in self.entity_list:
            if entry["enabled"]:
                self._build_entity(entry)
        for entry in self.source_list:
            self._build_source(entry)
        for b in self.entity_builds:
            self._resolve_fks(b)
        self._check_relations()
        self._check_constraint_names()
        diags = sorted(
            self.diags, key=lambda d: (d.path or "", d.line or 0, d.code)
        )
        result = CompileResult(None, diags)
        if result.ok:
            result.manifest = self._manifest()
        return result

    def _register(self, docs):
        for doc in docs:
            data = _get(doc, "data")
            pkg = _get(_get(doc, "ref"), "package")
            for i, ent in enumerate(data.get("entities") or []):
                uid = f"entity.{pkg}.{ent['name']}"
                ptr = f"/entities/{i}"
                key = uid.lower()
                if key in self.entities:
                    self._err("E201", f"duplicate entity {uid}", doc, f"{ptr}/name", uid)
                    continue
                fc = self._folder(doc)
                enabled = ent.get("enabled")
                if enabled is None:
                    enabled = _fcv(fc, "enabled")
                entry = {"doc": doc, "ptr": ptr, "data": ent, "pkg": pkg,
                         "uid": uid, "fc": fc, "enabled": enabled is not False}
                self.entities[key] = entry
                self.entity_list.append(entry)
            for kind, registry in (("domains", self.domains), ("templates", self.templates)):
                for i, item in enumerate(data.get(kind) or []):
                    ptr = f"/{kind}/{i}"
                    key = (pkg.lower(), item["name"].lower())
                    if key in registry:
                        self._err("E201", f"duplicate {kind[:-1]} {pkg}.{item['name']}",
                                  doc, f"{ptr}/name")
                        continue
                    registry[key] = {"doc": doc, "ptr": ptr, "data": item, "pkg": pkg}
            for si, src in enumerate(data.get("sources") or []):
                for ti, tbl in enumerate(src.get("tables") or []):
                    uid = f"source.{pkg}.{src['name']}.{tbl['name']}"
                    ptr = f"/sources/{si}/tables/{ti}"
                    if uid.lower() in self.source_keys:
                        self._err("E201", f"duplicate source table {uid}", doc, f"{ptr}/name", uid)
                        continue
                    self.source_keys.add(uid.lower())
                    self.source_list.append({"doc": doc, "ptr": ptr, "data": tbl,
                                             "src": src, "pkg": pkg, "uid": uid})

    # -- columns -----------------------------------------------------------
    def _make_column(self, c, doc, ptr, pkg, table, uid, dom_checks):
        spec = dict(c)
        type_doc, type_ptr = doc, f"{ptr}/type"
        dname = c.get("domain")
        if dname is not None:
            dom = _resolve_named(self.domains, dname, pkg)
            if dom is None:
                self._err("E203", f"unknown domain '{dname}'", doc, f"{ptr}/domain", uid)
            else:
                d = dom["data"]
                for k in ("type", "nullable", "description", "classification",
                          "tags", "accepted_values"):
                    if k not in c and k in d:
                        spec[k] = d[k]
                type_doc, type_ptr = dom["doc"], f"{dom['ptr']}/type"
                for n, expr in enumerate(d.get("checks") or [], 1):
                    cptr = f"{dom['ptr']}/checks/{n - 1}"
                    dom_checks.append((
                        {"name": f"ck_{table}_{c['name']}_{n}",
                         "expression": expr.replace("{column}", c["name"])},
                        dom["doc"], cptr, cptr,
                    ))
        lt, tstr = None, None
        ttext = spec.get("type")
        if ttext is not None:
            lt, tstr, msg = self._parse_type(ttext)
            if lt is None:
                self._err("E205", msg, type_doc, type_ptr, uid)
        dv = c.get("default")
        if dv is not None and not _valid_default(dv):
            self._err("E215", f"invalid default {dv!r} for column '{c['name']}'",
                      doc, f"{ptr}/default", uid)
        identity = c.get("identity", False)
        if identity is True and lt is not None and _get(lt, "name") not in _IDENTITY_TYPES:
            self._err("E213", f"identity column '{c['name']}' has type {tstr}, "
                              "not smallint, integer or bigint",
                      doc, f"{ptr}/identity", uid)
        col = self.mt.Column(
            name=c["name"],
            type=tstr,
            nullable=spec.get("nullable", True),
            default=dv,
            identity=identity,
            description=spec.get("description", ""),
            classification=spec.get("classification"),
            tags=list(spec.get("tags") or []),
            accepted_values=spec.get("accepted_values"),
            meta=dict(c.get("meta") or {}),
            renamed_from=c.get("renamed_from"),
        )
        return {"col": col, "lt": lt, "raw": c, "doc": doc, "ptr": ptr}

    def _build_columns(self, items, table, uid, dom_checks):
        records, by_name = [], {}
        for c, cdoc, cptr, cpkg, code, ddoc, dptr, dmsg in items:
            key = c["name"].lower()
            if key in by_name:
                self._err(code, dmsg, ddoc, dptr, uid)
                continue
            rec = self._make_column(c, cdoc, cptr, cpkg, table, uid, dom_checks)
            records.append(rec)
            by_name[key] = rec
        return records, by_name

    # -- keys --------------------------------------------------------------
    def _key_cols(self, cols, by_name, what, doc, ptrs, uid, check):
        out = []
        for c, p in zip(cols, ptrs):
            r = by_name.get(c.lower())
            if r is None:
                if check:
                    self._err("E211", f"column '{c}' in {what} does not exist on {uid}",
                              doc, p, uid)
                out.append(c)
            else:
                out.append(r["col"].name)
        return out

    def _build_keys(self, tdata, doc, ptr, table, uid, records, by_name, enf, check):
        mt = self.mt
        pk = None
        locs, key_lists = [], []
        decl = tdata.get("primary_key")
        flagged = [r for r in records if r["raw"].get("primary_key") is True]
        if decl and flagged:
            self._err("E214", f"{uid} declares its primary key both with primary_key "
                              "and with column-level primary_key flags",
                      doc, f"{ptr}/primary_key", uid)
        pk_spec = None
        if decl:
            is_long = isinstance(decl, dict)
            body = decl if is_long else {"columns": decl}
            cbase = f"{ptr}/primary_key" + ("/columns" if is_long else "")
            name = body.get("name") or f"pk_{table}"
            raw = list(body.get("columns") or [])
            cols = self._key_cols(raw, by_name, f"primary key {name}", doc,
                                  [f"{cbase}/{k}" for k in range(len(raw))], uid, check)
            pk_spec = (name, cols, body.get("enforcement"), doc, f"{ptr}/primary_key")
        elif flagged:
            pk_spec = (f"pk_{table}", [r["col"].name for r in flagged], None,
                       flagged[0]["doc"], f"{flagged[0]['ptr']}/primary_key")
        if pk_spec is not None:
            name, cols, e, ldoc, lptr = pk_spec
            pk = mt.KeyConstraint(name=name, columns=cols, enforcement=_enf(e, enf))
            for c in cols:
                r = by_name.get(c.lower())
                if r is not None:
                    if r["raw"].get("nullable") is True:
                        self._err("E212", f"primary key column '{r['col'].name}' of {uid} "
                                          "is declared nullable: true",
                                  r["doc"], f"{r['ptr']}/nullable", uid)
                    r["col"].nullable = False
            locs.append((name, ldoc, lptr))
            key_lists.append([c.lower() for c in cols])
        uks = []
        for k, uk in enumerate(tdata.get("unique_keys") or []):
            raw = list(uk.get("columns") or [])
            name = uk.get("name") or f"uq_{table}_" + "_".join(raw)
            base = f"{ptr}/unique_keys/{k}"
            cols = self._key_cols(raw, by_name, f"unique key {name}", doc,
                                  [f"{base}/columns/{j}" for j in range(len(raw))], uid, check)
            uks.append(mt.KeyConstraint(name=name, columns=cols,
                                        enforcement=_enf(uk.get("enforcement"), enf)))
            locs.append((name, doc, base))
        for r in records:
            if r["raw"].get("unique") is True:
                name = f"uq_{table}_{r['col'].name}"
                uks.append(mt.KeyConstraint(name=name, columns=[r["col"].name], enforcement=enf))
                locs.append((name, r["doc"], f"{r['ptr']}/unique"))
        key_lists.extend([c.lower() for c in u.columns] for u in uks)
        return pk, uks, locs, key_lists

    # -- checks ------------------------------------------------------------
    def _check_expr(self, expression, name, doc, ptr, by_name, uid):
        try:
            tree = sqlglot.parse_one(expression)
        except sqlglot.errors.SqlglotError:
            self._err("E216", f"check {name}: cannot parse expression '{expression}'",
                      doc, ptr, uid)
            return
        for colnode in tree.find_all(exp.Column):
            if colnode.name.lower() not in by_name:
                self._err("E211", f"column '{colnode.name}' in check {name} "
                                  f"does not exist on {uid}", doc, ptr, uid)

    # -- entities ----------------------------------------------------------
    def _build_entity(self, entry):
        mt = self.mt
        ent, doc, ptr, pkg, uid, fc = (entry["data"], entry["doc"], entry["ptr"],
                                       entry["pkg"], entry["uid"], entry["fc"])
        table = ent["name"]
        enf = _fcv(fc, "enforcement") or "auto"

        items = []
        for j, c in enumerate(ent.get("columns") or []):
            cptr = f"{ptr}/columns/{j}"
            items.append((c, doc, cptr, pkg, "E202", doc, f"{cptr}/name",
                          f"duplicate column '{c['name']}' in {uid}"))
        for k, tname in enumerate(ent.get("templates") or []):
            tptr = f"{ptr}/templates/{k}"
            t = _resolve_named(self.templates, tname, pkg)
            if t is None:
                self._err("E204", f"unknown template '{tname}'", doc, tptr, uid)
                continue
            for j, c in enumerate(t["data"].get("columns") or []):
                items.append((c, t["doc"], f"{t['ptr']}/columns/{j}", t["pkg"], "E218",
                              doc, tptr,
                              f"column '{c['name']}' of template '{tname}' duplicates "
                              f"an existing column of {uid}"))
        dom_checks = []
        records, by_name = self._build_columns(items, table, uid, dom_checks)

        pk, uks, key_locs, key_lists = self._build_keys(
            ent, doc, ptr, table, uid, records, by_name, enf, True)

        checks, check_locs = [], []
        unnamed = 0
        check_items = [(ck, doc, f"{ptr}/checks/{k}", f"{ptr}/checks/{k}/expression")
                       for k, ck in enumerate(ent.get("checks") or [])] + dom_checks
        for ck, cdoc, cptr, eptr in check_items:
            name = ck.get("name")
            if name is None:
                unnamed += 1
                name = f"ck_{table}_{unnamed}"
            expression = ck["expression"]
            self._check_expr(expression, name, cdoc, eptr, by_name, uid)
            checks.append(mt.Check(name=name, expression=expression,
                                   enforcement=_enf(ck.get("enforcement"), enf)))
            check_locs.append((name, cdoc, cptr))

        indexes, index_locs = [], []
        for k, ix in enumerate(ent.get("indexes") or []):
            raw = list(ix.get("columns") or [])
            name = ix.get("name") or f"ix_{table}_" + "_".join(raw)
            base = f"{ptr}/indexes/{k}"
            cols = self._key_cols(raw, by_name, f"index {name}", doc,
                                  [f"{base}/columns/{j}" for j in range(len(raw))], uid, True)
            indexes.append(mt.Index(name=name, columns=cols, unique=ix.get("unique", False)))
            index_locs.append((name, doc, base))

        pending = []
        for k, fk in enumerate(ent.get("foreign_keys") or []):
            fptr = f"{ptr}/foreign_keys/{k}"
            ncols = len(fk.get("columns") or [])
            pending.append({"spec": fk, "doc": doc, "loc": fptr,
                            "ref_ptr": f"{fptr}/references",
                            "col_ptrs": [f"{fptr}/columns/{j}" for j in range(ncols)],
                            "short": False})
        for r in records:
            ref = r["raw"].get("references")
            if ref is not None:
                rptr = f"{r['ptr']}/references"
                pending.append({"spec": {"columns": [r["col"].name], "references": ref},
                                "doc": r["doc"], "loc": rptr, "ref_ptr": rptr,
                                "col_ptrs": [f"{r['ptr']}/name"], "short": True})

        tags = []
        for t in list(_fcv(fc, "tags") or []) + list(ent.get("tags") or []):
            if t not in tags:
                tags.append(t)
        meta = dict(_fcv(fc, "meta") or {})
        meta.update(ent.get("meta") or {})
        defaults = _get(self.project, "defaults")
        schema = (ent.get("schema") or _fcv(fc, "schema")
                  or _get(defaults, "schema") or _get(self.target, "schema"))
        subject_area = ent.get("subject_area")
        if subject_area is None:
            subject_area = _fcv(fc, "subject_area")
        owner = ent.get("owner")
        if owner is None:
            owner = _fcv(fc, "owner")

        node = mt.Node(
            unique_id=uid,
            resource_type="entity",
            package=pkg,
            name=table,
            schema=schema,
            description=ent.get("description", ""),
            subject_area=subject_area,
            tags=tags,
            owner=owner,
            meta=meta,
            columns=[r["col"] for r in records],
            primary_key=pk,
            unique_keys=uks,
            foreign_keys=[],
            checks=checks,
            indexes=indexes,
            physical=dict(ent.get("physical") or {}),
            grants=[mt.Grant(privilege=g.get("privilege"), to=list(g.get("to") or []))
                    for g in ent.get("grants") or []],
            renamed_from=ent.get("renamed_from"),
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )
        b = {"uid": uid, "pkg": pkg, "name": table, "node": node, "doc": doc, "ptr": ptr,
             "is_source": False, "records": records, "by_name": by_name,
             "pk_cols": list(pk.columns) if pk is not None else [],
             "key_lists": key_lists, "key_sets": [set(k) for k in key_lists],
             "enf": enf, "pending": pending, "key_locs": key_locs, "fk_locs": [],
             "check_locs": check_locs, "index_locs": index_locs}
        self.builds[uid.lower()] = b
        self.entity_builds.append(b)

    # -- sources -----------------------------------------------------------
    def _build_source(self, entry):
        tbl, src, doc, ptr, pkg, uid = (entry["data"], entry["src"], entry["doc"],
                                        entry["ptr"], entry["pkg"], entry["uid"])
        table = tbl["name"]
        items = []
        for j, c in enumerate(tbl.get("columns") or []):
            cptr = f"{ptr}/columns/{j}"
            items.append((c, doc, cptr, pkg, "E202", doc, f"{cptr}/name",
                          f"duplicate column '{c['name']}' in {uid}"))
        records, by_name = self._build_columns(items, table, uid, [])
        pk, uks, _locs, key_lists = self._build_keys(
            tbl, doc, ptr, table, uid, records, by_name, "auto", False)
        node = self.mt.Node(
            unique_id=uid,
            resource_type="source",
            package=pkg,
            name=table,
            database=src.get("database"),
            schema=src.get("schema"),
            source_name=src["name"],
            description=tbl.get("description", ""),
            columns=[r["col"] for r in records],
            primary_key=pk,
            unique_keys=uks,
            original_file_path=_get(_get(doc, "ref"), "rel_path"),
        )
        self.builds[uid.lower()] = {
            "uid": uid, "pkg": pkg, "name": table, "node": node, "is_source": True,
            "records": records, "by_name": by_name,
            "pk_cols": list(pk.columns) if pk is not None else [],
            "key_lists": key_lists,
        }

    # -- foreign keys ------------------------------------------------------
    def _resolve_ref(self, text, pkg, doc, ptr, uid):
        parsed = _parse_ref(text)
        if parsed is not None:
            kind, p, n = parsed
            if kind == "entity":
                key = f"entity.{p or pkg}.{n}".lower()
                entry = self.entities.get(key)
                if entry is not None and not entry["enabled"]:
                    self._err("E207", f"reference {text} names disabled entity {entry['uid']}",
                              doc, ptr, uid)
                    return None
            else:
                key = f"source.{pkg}.{p}.{n}".lower()
            tgt = self.builds.get(key)
            if tgt is not None:
                return tgt
        self._err("E206", f"unresolved reference {text}", doc, ptr, uid)
        return None

    def _resolve_fks(self, b):
        mt = self.mt
        node, uid, table = b["node"], b["uid"], b["name"]
        by_name = b["by_name"]
        counts = {}
        for p in b["pending"]:
            spec, doc, loc = p["spec"], p["doc"], p["loc"]
            text = spec["references"]
            tgt = self._resolve_ref(text, b["pkg"], doc, p["ref_ptr"], uid)
            if tgt is not None:
                tkey = tgt["uid"].lower()
                n = counts.get(tkey, 0) + 1
                counts[tkey] = n
                name = spec.get("name") or (f"fk_{table}_{tgt['name']}"
                                            + (f"_{n}" if n > 1 else ""))
            else:
                name = spec.get("name") or text
            cols = list(spec.get("columns") or [])
            child = self._key_cols(cols, by_name, f"foreign key {name}", doc,
                                   p["col_ptrs"], uid, True)
            if tgt is None:
                continue
            child_recs = [by_name.get(c.lower()) for c in cols]
            no_cols = tgt["is_source"] and not tgt["records"]
            if p["short"]:
                if len(tgt["pk_cols"]) != 1:
                    self._err("E219", f"column '{cols[0]}' references {tgt['uid']}, whose "
                                      "primary key is not exactly one column", doc, loc, uid)
                    continue
                rc = list(tgt["pk_cols"])
            else:
                rc = spec.get("referenced_columns")
                if rc is None:
                    if no_cols:
                        self._err("E208", f"foreign key {name}: referenced_columns must be "
                                          f"given for {tgt['uid']}, which declares no columns",
                                  doc, loc, uid)
                        continue
                    rc = list(tgt["pk_cols"])
                rc = list(rc)
            if not no_cols and [x.lower() for x in rc] not in tgt["key_lists"]:
                self._err("E208", f"foreign key {name}: referenced columns "
                                  f"({', '.join(rc)}) are not the primary key or a unique "
                                  f"key of {tgt['uid']}", doc, loc, uid)
            if len(cols) != len(rc):
                self._err("E209", f"foreign key {name}: {len(cols)} columns but "
                                  f"{len(rc)} referenced columns", doc, loc, uid)
            if not no_cols:
                for cr, pc in zip(child_recs, rc):
                    pr = tgt["by_name"].get(pc.lower())
                    if (cr is not None and pr is not None and cr["lt"] is not None
                            and pr["lt"] is not None and not self._compat(cr["lt"], pr["lt"])):
                        self._err("E210",
                                  f"foreign key {name}: column {uid}.{cr['col'].name} "
                                  f"({cr['col'].type}) is not compatible with "
                                  f"{tgt['uid']}.{pr['col'].name} ({pr['col'].type})",
                                  doc, loc, uid)
            ref_cols = []
            for x in rc:
                pr = tgt["by_name"].get(x.lower())
                ref_cols.append(pr["col"].name if pr is not None else x)
            cardinality = spec.get("cardinality")
            if cardinality is None:
                cardinality = ("one_to_one" if {c.lower() for c in cols} in b["key_sets"]
                               else "many_to_one")
            optional = spec.get("optional")
            if optional is None:
                optional = any(r["col"].nullable for r in child_recs if r is not None)
            node.foreign_keys.append(mt.ForeignKey(
                name=name,
                columns=child,
                ref_unique_id=tgt["uid"],
                referenced_columns=ref_cols,
                on_delete=spec.get("on_delete", "no_action"),
                on_update=spec.get("on_update", "no_action"),
                cardinality=cardinality,
                optional=optional,
                enforcement=_enf(spec.get("enforcement"), b["enf"]),
            ))
            b["fk_locs"].append((name, doc, loc))

    # -- cross-entity checks -----------------------------------------------
    def _check_relations(self):
        seen = set()
        for b in self.entity_builds:
            rk = self.mt.relation_key(b["node"])
            if rk in seen:
                self._err("E201", f"{b['uid']} has the same relation {rk} as another entity",
                          b["doc"], f"{b['ptr']}/name", b["uid"])
            seen.add(rk)

    def _check_constraint_names(self):
        seen = set()
        for b in self.entity_builds:
            schema = b["node"].schema
            skey = str(schema).lower()
            for name, doc, ptr in (b["key_locs"] + b["fk_locs"]
                                   + b["check_locs"] + b["index_locs"]):
                k = (skey, name.lower())
                if k in seen:
                    self._err("E217", f"constraint name '{name}' is already used in "
                                      f"schema '{schema}'", doc, ptr, b["uid"])
                seen.add(k)

    # -- manifest ----------------------------------------------------------
    def _manifest(self):
        defaults = _get(self.project, "defaults")
        nodes = {}
        for b in sorted(self.builds.values(), key=lambda x: x["uid"]):
            nodes[b["uid"]] = b["node"]
        return self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=_get(self.project, "name"),
            target_name=_get(self.target, "target_name"),
            adapter_type=_get(self.target, "type"),
            defaults={
                "enforcement": _get(defaults, "enforcement"),
                "strict_constraints": _get(defaults, "strict_constraints"),
                "constraint_validation": _get(defaults, "constraint_validation"),
            },
            nodes=nodes,
        )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compile_documents(docs, project, target, *, repo_root=None):
    deps = _Deps(repo_root)
    return _Compiler(docs, project, target, deps).run()


def compile_project(project, target, *, repo_root=None):
    deps = _Deps(repo_root)
    try:
        docs = deps.mfl.load_all(project, target=target, repo_root=repo_root)
    except deps.mfl.LoadError as e:
        return CompileResult(None, [Diagnostic(
            "error", "E101", _get(e, "message"), _get(e, "path"), _get(e, "line"), None)])
    return compile_documents(docs, project, target, repo_root=repo_root)
