"""Model compiler: turns a project's model files into one validated Manifest."""
from __future__ import annotations

import copy
import importlib.util
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

import sqlglot
from sqlglot import errors as _sqlerr
from sqlglot import exp as _exp


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dep(slug, modname, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    is_pkg = not os.path.isfile(flat)
    path = os.path.join(base, modname, "__init__.py") if is_pkg else flat
    existing = sys.modules.get(modname)
    efile = getattr(existing, "__file__", None) if existing is not None else None
    if efile and os.path.realpath(efile) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _g(o, k):
    if isinstance(o, dict):
        return o.get(k)
    return getattr(o, k, None)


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
        return not any(_g(d, "severity") == "error" for d in self.diagnostics)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_DEFAULT_RE = re.compile(
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)|'(?:[^']|'')*'|true|false|null|current_timestamp|current_date",
    re.IGNORECASE)
_REF1 = re.compile(r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*\)\s*$""")
_REF2 = re.compile(r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*$""")
_SRC = re.compile(r"""^\s*source\(\s*(['"])([^'"]*)\1\s*,\s*(['"])([^'"]*)\3\s*\)\s*$""")
_IDENTITY_TYPES = ("smallint", "integer", "bigint")


def _fcget(fc, k):
    for key in (k, "+" + k):
        if isinstance(fc, dict):
            if key in fc:
                return fc[key]
        elif hasattr(fc, key):
            return getattr(fc, key)
    return None


def _rel(project, path):
    if not (isinstance(path, str) and os.path.isabs(path)):
        return path
    rel = os.path.relpath(path, _g(project, "project_dir")).replace(os.sep, "/")
    inst = str(_g(project, "packages_install_path")).strip("/").replace(os.sep, "/") + "/"
    if rel.startswith(inst):
        rel = rel[len(inst):].split("/", 1)[-1]
    return rel


class _Col:
    __slots__ = ("raw", "doc", "ptr", "pkg", "col", "lt")

    def __init__(self, raw, doc, ptr, pkg, col, lt):
        self.raw, self.doc, self.ptr, self.pkg, self.col, self.lt = raw, doc, ptr, pkg, col, lt


class _State:
    def __init__(self, **kw):
        self.__dict__.update(kw)


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------

class _Compiler:
    def __init__(self, project, target, repo_root):
        self.mt = _load_dep("manifest-types", "manifest_types", repo_root)
        self.lfl = _load_dep("model-file-loader", "model_file_loader", repo_root)
        self.ms = _load_dep("model-schema", "model_schema", repo_root)
        self.pc = _load_dep("project-config", "project_config", repo_root)
        self.ts = _load_dep("type-system", "type_system", repo_root)
        self.project = project
        self.target = target
        self.diags = []
        self._seen = set()
        self.domains = {}
        self.templates = {}
        self.nodes = {}
        self.disabled = set()
        self.entity_ids = set()
        self.entities = []
        self.sources = []
        self._types = {}
        self._checks = {}

    # -- diagnostics -------------------------------------------------------
    def _add(self, code, message, doc, ptr, node=None):
        path = _g(_g(doc, "ref"), "rel_path")
        line = self.lfl.line_of(doc, ptr)
        key = (path, line, code, message)
        if key in self._seen:
            return
        self._seen.add(key)
        self.diags.append(Diagnostic("error", code, message, path, line, node))

    # -- driver ------------------------------------------------------------
    def run(self, docs):
        valid = []
        for doc in docs:
            issues = self.ms.validate(_g(doc, "data"))
            for iss in issues:
                self._add("E102", str(_g(iss, "message")), doc, _g(iss, "pointer"))
            if not issues:
                valid.append(doc)
        for doc in valid:
            self._register_defs(doc)
        for doc in valid:
            self._register_sources(doc)
        for doc in valid:
            self._register_entities(doc)
        self._relation_keys()
        for st in self.entities:
            self._foreign_keys(st)
        self._constraint_names()
        self.diags.sort(key=lambda d: (d.path is not None, d.path or "",
                                       d.line is not None, d.line or 0, d.code))
        result = CompileResult(None, self.diags)
        if result.ok:
            result.manifest = self._manifest()
        return result

    # -- definitions -------------------------------------------------------
    def _register_defs(self, doc):
        data = _g(doc, "data")
        pkg = _g(_g(doc, "ref"), "package")
        for kind, table in (("domains", self.domains), ("templates", self.templates)):
            for i, d in enumerate(data.get(kind) or []):
                key = (pkg.lower(), d["name"].lower())
                ptr = f"/{kind}/{i}"
                if key in table:
                    self._add("E201", f"duplicate {kind[:-1]} {pkg}.{d['name']}", doc, ptr)
                else:
                    table[key] = (d, doc, ptr, pkg)

    def _lookup(self, table, name, pkg):
        s = str(name)
        p, n = s.split(".", 1) if "." in s else (pkg, s)
        return table.get((str(p).lower(), n.lower()))

    def _parse_type(self, text):
        r = self._types.get(text)
        if r is None:
            try:
                lt = self.ts.parse_type(text)
                r = (lt, self.ts.format_type(lt), None)
            except self.ts.TypeParseError as e:
                r = (None, text, str(e))
            self._types[text] = r
        return r

    # -- columns -----------------------------------------------------------
    def _columns(self, entries, owner, uid):
        cols, colmap, dchecks = [], {}, []
        for raw, doc, ptr, pkg, tref in entries:
            name = raw["name"]
            low = name.lower()
            if low in colmap:
                if tref is None:
                    self._add("E202", f"duplicate column {name} on {owner}", doc, ptr + "/name", uid)
                else:
                    self._add("E218", f"template column {name} duplicates an existing column of {owner}",
                              tref[0], tref[1], uid)
            ci = self._column(raw, doc, ptr, pkg, owner, uid, dchecks)
            cols.append(ci)
            colmap.setdefault(low, ci)
        return cols, colmap, dchecks

    def _column(self, raw, doc, ptr, pkg, owner, uid, dchecks):
        name = raw["name"]
        dom = None
        if raw.get("domain") is not None:
            dom = self._lookup(self.domains, raw["domain"], pkg)
            if dom is None:
                self._add("E203", f"unknown domain '{raw['domain']}'", doc, ptr + "/domain", uid)
        dd = dom[0] if dom is not None else {}

        def pick(k, default):
            if k in raw:
                return raw[k]
            if k in dd:
                return dd[k]
            return default

        ttext = None
        if "type" in raw:
            ttext, tdoc, tptr = raw["type"], doc, ptr + "/type"
        elif dom is not None:
            ttext, tdoc, tptr = dd.get("type"), dom[1], dom[2] + "/type"
        lt, tstr = None, ttext
        if ttext is not None:
            lt, tstr, err = self._parse_type(ttext)
            if err is not None:
                self._add("E205", err, tdoc, tptr, uid)

        default = raw.get("default")
        if default is not None and not _DEFAULT_RE.fullmatch(str(default)):
            self._add("E215", f"invalid default {default} on column {name}", doc, ptr + "/default", uid)
        identity = raw.get("identity") is True
        if identity and lt is not None and _g(lt, "name") not in _IDENTITY_TYPES:
            self._add("E213", f"identity column {name} has type {tstr}, not smallint, integer or bigint",
                      doc, ptr + "/identity", uid)

        if dom is not None:
            for n, ex in enumerate(dd.get("checks") or [], 1):
                dchecks.append((f"ck_{owner}_{name}_{n}", str(ex).replace("{column}", name),
                                dom[1], f"{dom[2]}/checks/{n - 1}", doc, ptr + "/domain"))

        av = pick("accepted_values", None)
        col = self.mt.Column(
            name=name, type=tstr, nullable=bool(pick("nullable", True)), default=default,
            identity=identity, description=pick("description", "") or "",
            classification=pick("classification", None), tags=list(pick("tags", []) or []),
            accepted_values=list(av) if av is not None else None,
            meta=copy.deepcopy(raw.get("meta") or {}), renamed_from=raw.get("renamed_from"))
        return _Col(raw, doc, ptr, pkg, col, lt)

    # -- keys --------------------------------------------------------------
    def _resolve_names(self, names, colmap, no_cols):
        out, missing = [], []
        for j, n in enumerate(names):
            ci = colmap.get(str(n).lower())
            if ci is None:
                out.append(n)
                if not no_cols:
                    missing.append((j, n))
            else:
                out.append(ci.col.name)
        return out, missing

    def _e211(self, missing, cname, owner, doc, cptr, uid):
        for j, n in missing:
            self._add("E211", f"column '{n}' in {cname} does not exist on {owner}", doc, f"{cptr}/{j}", uid)

    @staticmethod
    def _enf(v, fenf):
        if fenf and v in (None, "auto"):
            return fenf
        return v or "auto"

    def _keys(self, d, doc, base, owner, uid, cols, colmap, fenf, no_cols):
        KC = self.mt.KeyConstraint
        pk_raw = d.get("primary_key")
        flagged = [ci for ci in cols if ci.raw.get("primary_key") is True]
        pk, pk_loc = None, None
        if pk_raw and flagged:
            self._add("E214", f"primary key of {owner} is declared both on the entity and on its columns",
                      doc, base + "/primary_key", uid)
        if pk_raw:
            long = isinstance(pk_raw, dict)
            names = (pk_raw.get("columns") or []) if long else pk_raw
            pname = (pk_raw.get("name") if long else None) or f"pk_{owner}"
            penf = pk_raw.get("enforcement") if long else None
            cptr = base + ("/primary_key/columns" if long else "/primary_key")
            out, miss = self._resolve_names(names, colmap, no_cols)
            self._e211(miss, pname, owner, doc, cptr, uid)
            pk = KC(name=pname, columns=out, enforcement=self._enf(penf, fenf))
            pk_loc = (doc, base + "/primary_key")
        elif flagged:
            pk = KC(name=f"pk_{owner}", columns=[ci.col.name for ci in flagged],
                    enforcement=self._enf(None, fenf))
            pk_loc = (flagged[0].doc, flagged[0].ptr + "/primary_key")
        if pk is not None:
            for n in pk.columns:
                ci = colmap.get(str(n).lower())
                if ci is not None:
                    if ci.raw.get("nullable") is True:
                        self._add("E212", f"primary key column {ci.col.name} of {owner} is declared nullable",
                                  ci.doc, ci.ptr + "/nullable", uid)
                    ci.col.nullable = False

        uks = []
        for j, uk in enumerate(d.get("unique_keys") or []):
            out, miss = self._resolve_names(uk.get("columns") or [], colmap, no_cols)
            uname = uk.get("name") or f"uq_{owner}_" + "_".join(str(x) for x in out)
            self._e211(miss, uname, owner, doc, f"{base}/unique_keys/{j}/columns", uid)
            uks.append((KC(name=uname, columns=out, enforcement=self._enf(uk.get("enforcement"), fenf)),
                        (doc, f"{base}/unique_keys/{j}")))
        for ci in cols:
            if ci.raw.get("unique") is True:
                uks.append((KC(name=f"uq_{owner}_{ci.col.name}", columns=[ci.col.name],
                               enforcement=self._enf(None, fenf)),
                            (ci.doc, ci.ptr + "/unique")))
        return pk, pk_loc, uks

    # -- sources -----------------------------------------------------------
    def _register_sources(self, doc):
        data = _g(doc, "data")
        ref = _g(doc, "ref")
        pkg = _g(ref, "package")
        for si, src in enumerate(data.get("sources") or []):
            for ti, t in enumerate(src.get("tables") or []):
                tbase = f"/sources/{si}/tables/{ti}"
                tname = t["name"]
                uid = f"source.{pkg}.{src['name']}.{tname}"
                if uid.lower() in self.nodes:
                    self._add("E201", f"duplicate source table {uid}", doc, tbase, uid)
                    continue
                entries = [(c, doc, f"{tbase}/columns/{k}", pkg, None)
                           for k, c in enumerate(t.get("columns") or [])]
                cols, colmap, _ = self._columns(entries, tname, uid)
                no_cols = not cols
                pk, _pk_loc, uks = self._keys(t, doc, tbase, tname, uid, cols, colmap, None, no_cols)
                node = self.mt.Node(
                    unique_id=uid, resource_type="source", package=pkg, name=tname,
                    database=src.get("database"), schema=src.get("schema"), source_name=src["name"],
                    description=t.get("description") or "", columns=[ci.col for ci in cols],
                    primary_key=pk, unique_keys=[k for k, _ in uks],
                    original_file_path=_g(ref, "rel_path"))
                st = _State(uid=uid, node=node, colmap=colmap, no_cols=no_cols)
                self.nodes[uid.lower()] = st
                self.sources.append(st)

    # -- entities ----------------------------------------------------------
    def _register_entities(self, doc):
        data = _g(doc, "data")
        ref = _g(doc, "ref")
        pkg = _g(ref, "package")
        for i, e in enumerate(data.get("entities") or []):
            base = f"/entities/{i}"
            name = e["name"]
            uid = f"entity.{pkg}.{name}"
            if uid.lower() in self.entity_ids:
                self._add("E201", f"duplicate entity {uid}", doc, base, uid)
                continue
            self.entity_ids.add(uid.lower())
            fc = self.pc.folder_config(self.project, pkg, _g(ref, "rel_dir"))
            if "enabled" in e:
                enabled = bool(e["enabled"])
            else:
                fv = _fcget(fc, "enabled")
                enabled = fv is None or bool(fv)
            if not enabled:
                self.disabled.add(uid.lower())
                continue
            self._entity(e, doc, base, pkg, name, uid, fc)

    def _entity(self, e, doc, base, pkg, name, uid, fc):
        mt = self.mt
        fenf = _fcget(fc, "enforcement") or None
        entries = [(c, doc, f"{base}/columns/{k}", pkg, None) for k, c in enumerate(e.get("columns") or [])]
        for j, tn in enumerate(e.get("templates") or []):
            found = self._lookup(self.templates, tn, pkg)
            if found is None:
                self._add("E204", f"unknown template '{tn}'", doc, f"{base}/templates/{j}", uid)
                continue
            td, tdoc, tptr, tpkg = found
            for k, c in enumerate(td.get("columns") or []):
                entries.append((c, tdoc, f"{tptr}/columns/{k}", tpkg, (doc, f"{base}/templates/{j}")))
        cols, colmap, dchecks = self._columns(entries, name, uid)
        pk, pk_loc, uks = self._keys(e, doc, base, name, uid, cols, colmap, fenf, False)

        checks = []
        n = 0
        for j, ch in enumerate(e.get("checks") or []):
            nm = ch.get("name")
            if not nm:
                n += 1
                nm = f"ck_{name}_{n}"
            expr = ch.get("expression")
            self._check_expr(expr, nm, name, colmap, doc, f"{base}/checks/{j}/expression", uid)
            checks.append((mt.Check(name=nm, expression=expr, enforcement=self._enf(ch.get("enforcement"), fenf)),
                           (doc, f"{base}/checks/{j}")))
        for nm, expr, ddoc, dptr, cdoc, cptr in dchecks:
            self._check_expr(expr, nm, name, colmap, ddoc, dptr, uid)
            checks.append((mt.Check(name=nm, expression=expr, enforcement=self._enf(None, fenf)), (cdoc, cptr)))

        indexes = []
        for j, ix in enumerate(e.get("indexes") or []):
            out, miss = self._resolve_names(ix.get("columns") or [], colmap, False)
            nm = ix.get("name") or f"ix_{name}_" + "_".join(str(x) for x in out)
            self._e211(miss, nm, name, doc, f"{base}/indexes/{j}/columns", uid)
            indexes.append((mt.Index(name=nm, columns=out, unique=bool(ix.get("unique", False))),
                            (doc, f"{base}/indexes/{j}")))

        defaults = _g(self.project, "defaults")
        schema = (e.get("schema") or _fcget(fc, "schema") or defaults.get("schema")
                  or _g(self.target, "schema"))
        tags = []
        for t in list(_fcget(fc, "tags") or []) + list(e.get("tags") or []):
            if t not in tags:
                tags.append(t)
        meta = copy.deepcopy(_fcget(fc, "meta") or {})
        meta.update(copy.deepcopy(e.get("meta") or {}))
        subject_area = e.get("subject_area") if e.get("subject_area") is not None else _fcget(fc, "subject_area")
        owner = e.get("owner") if e.get("owner") is not None else _fcget(fc, "owner")

        node = mt.Node(
            unique_id=uid, resource_type="entity", package=pkg, name=name, schema=schema,
            description=e.get("description") or "", subject_area=subject_area, tags=tags,
            owner=owner, meta=meta, columns=[ci.col for ci in cols], primary_key=pk,
            unique_keys=[k for k, _ in uks], checks=[c for c, _ in checks],
            indexes=[x for x, _ in indexes], physical=copy.deepcopy(e.get("physical") or {}),
            grants=[mt.Grant(privilege=g.get("privilege"), to=list(g.get("to") or []))
                    for g in (e.get("grants") or [])],
            renamed_from=e.get("renamed_from"),
            original_file_path=_g(_g(doc, "ref"), "rel_path"))
        st = _State(uid=uid, node=node, colmap=colmap, no_cols=False, raw=e, doc=doc, base=base,
                    pkg=pkg, name=name, fenf=fenf, cols=cols, pk_loc=pk_loc,
                    uk_locs=[(k.name, loc) for k, loc in uks],
                    check_locs=[(c.name, loc) for c, loc in checks],
                    index_locs=[(x.name, loc) for x, loc in indexes], fk_locs=[])
        self.nodes[uid.lower()] = st
        self.entities.append(st)

    def _check_expr(self, expr, nm, owner, colmap, doc, ptr, uid):
        r = self._checks.get(expr)
        if r is None:
            try:
                tree = sqlglot.parse_one(expr)
                r = (False, [c.name for c in tree.find_all(_exp.Column)])
            except _sqlerr.SqlglotError:
                r = (True, [])
            self._checks[expr] = r
        if r[0]:
            self._add("E216", f"check {nm}: cannot parse expression {expr}", doc, ptr, uid)
        for cn in r[1]:
            if cn.lower() not in colmap:
                self._add("E211", f"column '{cn}' in {nm} does not exist on {owner}", doc, ptr, uid)

    # -- relation keys -----------------------------------------------------
    def _relation_keys(self):
        seen = {}
        for st in self.entities:
            rk = str(self.mt.relation_key(st.node)).lower()
            if rk in seen:
                self._add("E201", f"entity {st.uid} has the same relation {rk} as {seen[rk]}",
                          st.doc, st.base, st.uid)
            else:
                seen[rk] = st.uid

    # -- foreign keys ------------------------------------------------------
    def _resolve_ref(self, text, pkg, doc, ptr, uid):
        s = str(text)
        uid_t = None
        m = _REF1.match(s)
        if m:
            uid_t = f"entity.{pkg}.{m.group(2)}"
        else:
            m = _REF2.match(s)
            if m:
                uid_t = f"entity.{m.group(2)}.{m.group(4)}"
            else:
                m = _SRC.match(s)
                if m:
                    uid_t = f"source.{pkg}.{m.group(2)}.{m.group(4)}"
        key = uid_t.lower() if uid_t else None
        if key in self.disabled:
            self._add("E207", f"reference {s} names disabled entity {uid_t}", doc, ptr, uid)
            return None
        st = self.nodes.get(key)
        if st is None:
            self._add("E206", f"unresolved reference {s}", doc, ptr, uid)
        return st

    def _foreign_keys(self, st):
        e = st.raw
        entries = []
        for j, fk in enumerate(e.get("foreign_keys") or []):
            ptr = f"{st.base}/foreign_keys/{j}"
            entries.append((fk, fk.get("references"), fk.get("columns") or [], st.doc, ptr,
                            ptr + "/references", st.pkg, False))
        for ci in st.cols:
            if ci.raw.get("references") is not None:
                rptr = ci.ptr + "/references"
                entries.append(({}, ci.raw["references"], [ci.col.name], ci.doc, rptr, rptr, ci.pkg, True))

        node = st.node
        child_keys = ([node.primary_key] if node.primary_key is not None else []) + list(node.unique_keys)
        counts = {}
        for fk, text, cnames, doc, ptr, refptr, pkg, short in entries:
            tgt = self._resolve_ref(text, pkg, doc, refptr, st.uid)
            if tgt is None:
                continue
            tpk = tgt.node.primary_key
            tpk_cols = list(tpk.columns) if tpk is not None else []
            if short and len(tpk_cols) != 1:
                self._add("E219", f"{text} does not have a single-column primary key", doc, refptr, st.uid)
                continue
            counts[tgt.uid] = counts.get(tgt.uid, 0) + 1
            nm = fk.get("name") or (f"fk_{st.name}_{tgt.node.name}"
                                    + (f"_{counts[tgt.uid]}" if counts[tgt.uid] > 1 else ""))
            cols, miss = self._resolve_names(cnames, st.colmap, False)
            self._e211(miss, nm, st.name, doc, ptr + "/columns", st.uid)

            rc_given = fk.get("referenced_columns")
            if tgt.no_cols:
                rc = list(rc_given or [])
                if not rc_given:
                    self._add("E208", f"foreign key {nm}: referenced_columns must be given for {tgt.uid}, "
                                      f"which declares no columns", doc, ptr, st.uid)
                elif len(rc) != len(cols):
                    self._add("E209", f"foreign key {nm}: {len(cols)} columns but {len(rc)} referenced columns",
                              doc, ptr, st.uid)
            else:
                rc = list(rc_given) if rc_given else tpk_cols
                want = [str(x).lower() for x in rc]
                keys = ([tpk] if tpk is not None else []) + list(tgt.node.unique_keys)
                match = next((k.columns for k in keys if [str(c).lower() for c in k.columns] == want), None)
                if match is None:
                    self._add("E208", f"foreign key {nm}: referenced columns {', '.join(str(x) for x in rc)} "
                                      f"are not the primary key or a unique key of {tgt.uid}", doc, ptr, st.uid)
                else:
                    rc = list(match)
                if len(rc) != len(cols):
                    self._add("E209", f"foreign key {nm}: {len(cols)} columns but {len(rc)} referenced columns",
                              doc, ptr, st.uid)
                else:
                    for c, p in zip(cols, rc):
                        cci = st.colmap.get(str(c).lower())
                        pci = tgt.colmap.get(str(p).lower())
                        if (cci is not None and pci is not None and cci.lt is not None and pci.lt is not None
                                and not self.ts.fk_compatible(cci.lt, pci.lt)):
                            self._add("E210", f"foreign key {nm}: column {st.name}.{c} ({cci.col.type}) is not "
                                              f"compatible with {tgt.node.name}.{p} ({pci.col.type})",
                                      doc, ptr, st.uid)

            cset = {str(c).lower() for c in cols}
            card = fk.get("cardinality") or (
                "one_to_one" if any({str(c).lower() for c in k.columns} == cset for k in child_keys)
                else "many_to_one")
            if "optional" in fk:
                optional = bool(fk["optional"])
            else:
                optional = any(st.colmap[str(c).lower()].col.nullable
                               for c in cols if str(c).lower() in st.colmap)
            node.foreign_keys.append(self.mt.ForeignKey(
                name=nm, columns=cols, ref_unique_id=tgt.node.unique_id, referenced_columns=rc,
                on_delete=fk.get("on_delete") or "no_action", on_update=fk.get("on_update") or "no_action",
                cardinality=card, optional=optional, enforcement=self._enf(fk.get("enforcement"), st.fenf)))
            st.fk_locs.append((nm, (doc, ptr)))

    # -- constraint names --------------------------------------------------
    def _constraint_names(self):
        seen = {}
        for st in self.entities:
            sch = str(st.node.schema).lower()
            items = []
            if st.node.primary_key is not None:
                items.append((st.node.primary_key.name, st.pk_loc))
            items += st.uk_locs + st.fk_locs + st.check_locs + st.index_locs
            for nm, (doc, ptr) in items:
                k = (sch, str(nm).lower())
                if k in seen:
                    self._add("E217", f"constraint name {nm} in schema {st.node.schema} is already used by "
                                      f"{seen[k]}", doc, ptr, st.uid)
                else:
                    seen[k] = st.uid

    # -- manifest ----------------------------------------------------------
    def _manifest(self):
        d = _g(self.project, "defaults")
        allnodes = [s.node for s in self.entities] + [s.node for s in self.sources]
        allnodes.sort(key=lambda n: n.unique_id)
        return self.mt.Manifest(
            metadata=self.mt.new_metadata(),
            project_name=_g(self.project, "name"),
            target_name=_g(self.target, "target_name"),
            adapter_type=_g(self.target, "type"),
            defaults={"enforcement": d["enforcement"],
                      "strict_constraints": d["strict_constraints"],
                      "constraint_validation": d["constraint_validation"]},
            nodes={n.unique_id: n for n in allnodes})


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compile_documents(docs: list, project, target, *, repo_root: str = None) -> CompileResult:
    return _Compiler(project, target, repo_root).run(list(docs))


def compile_project(project, target, *, repo_root: str = None) -> CompileResult:
    lfl = _load_dep("model-file-loader", "model_file_loader", repo_root)
    try:
        docs = lfl.load_all(project, target=target, repo_root=repo_root)
    except lfl.LoadError as e:
        diag = Diagnostic("error", "E101", str(_g(e, "message")),
                          _rel(project, _g(e, "path")), _g(e, "line"), None)
        return CompileResult(None, [diag])
    return compile_documents(docs, project, target, repo_root=repo_root)
