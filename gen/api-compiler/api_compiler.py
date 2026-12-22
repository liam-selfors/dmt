"""API compiler: turns the `api` section of a model file into a compiled Api."""
import importlib.util
import os
import re
import sys
from dataclasses import dataclass
from typing import Any, List

__all__ = ["compile_api", "ApiResult", "ApiIssue"]


@dataclass
class ApiResult:
    api: Any
    issues: List["ApiIssue"]


@dataclass(frozen=True)
class ApiIssue:
    code: str
    message: str
    pointer: str


_HIDDEN = {"pii", "restricted", "confidential"}
_BAD = {"binary", "geography", "array", "struct"}
_FILTER_BAD = _BAD | {"json"}
_KEY_TYPES = {"string", "char", "smallint", "integer", "bigint", "uuid", "date"}
_NUMERIC = {"smallint", "integer", "bigint", "decimal", "float32", "float64"}
_INTS = {"smallint", "integer", "bigint"}
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_SHAPE = re.compile(r"^[A-Z][A-Za-z0-9]*$")
_PARAM = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\}$")
_REF = re.compile(
    r"""^\s*ref\(\s*(['"])([^'"]*)\1\s*(?:,\s*(['"])([^'"]*)\3\s*)?\)\s*$"""
)


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _esc(token):
    return token.replace("~", "~0").replace("/", "~1")


def _order(section, pointer):
    out = []
    cur = section
    for tok in pointer.split("/")[2:]:
        tok = tok.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict):
            out.append(list(cur).index(tok))
            cur = cur[tok]
        else:
            out.append(int(tok))
            cur = cur[int(tok)]
    return out


def _norm(path):
    return re.sub(r"\{[^}]*\}", "{}", path)


def _segkey(path):
    return tuple((1, "") if s.startswith("{") else (0, s) for s in path.split("/")[1:])


def _find_col(node, text):
    low = text.lower()
    for c in _g(node, "columns"):
        if _g(c, "name").lower() == low:
            return c
    return None


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(repo_root, slug, name):
    base = None if repo_root is None else os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name, "__init__.py")
    search = [os.path.join(base, name)]
    if not os.path.isfile(path):
        path = os.path.join(base, name + ".py")
        search = None
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class _Compiler:
    def __init__(self, section, manifest, package, at, ts):
        self.section = section
        self.package = package
        self.at = at
        self.ts = ts
        self.issues = []
        self.nodes = _g(manifest, "nodes")
        self.entities = {}
        self.names = {}
        for node in self.nodes.values():
            if _g(node, "resource_type") == "entity":
                self.entities[(_g(node, "package").lower(), _g(node, "name").lower())] = node
                self.names[_g(node, "unique_id")] = _g(node, "name")
        self.shape_names = set(section.get("shapes", {}))
        self.table_names = set()
        self.seen_paths = {}
        self.endpoints = []
        self.path_uses = []
        self.returned = {}
        self.has_user = "current_user" in section

    # -- helpers --------------------------------------------------------

    def err(self, code, message, pointer):
        self.issues.append(ApiIssue(code, message, pointer))

    def entity(self, name):
        return self.entities.get((self.package.lower(), name.lower()))

    def _ref(self, text):
        m = _REF.match(text)
        if m is None:
            return None
        if m.group(4) is None:
            return self.entity(m.group(2))
        return self.entities.get((m.group(2).lower(), m.group(4).lower()))

    def _type(self, col):
        return _g(self.ts.parse_type(_g(col, "type")), "name")

    def _is_key(self, node, cols):
        wanted = {_g(c, "name").lower() for c in cols}
        keys = list(_g(node, "unique_keys"))
        pk = _g(node, "primary_key")
        if pk is not None:
            keys.append(pk)
        return any({c.lower() for c in _g(k, "columns")} == wanted for k in keys)

    def _resolve(self, node, items):
        out = []
        seen = set()
        ok = True
        ename = _g(node, "name")
        for text, ptr, extra in items:
            col = _find_col(node, text)
            if col is None:
                self.err("E402", f"{ename} has no column {text}", ptr)
                ok = False
                continue
            low = text.lower()
            if low in seen:
                self.err("E405", f"column {text} is listed twice", ptr)
                ok = False
                continue
            seen.add(low)
            out.append((col, ptr, extra))
        return out, ok

    def _table_name(self, base):
        name = base
        n = 2
        while name in self.table_names:
            name = f"{base}_{n}"
            n += 1
        self.table_names.add(name)
        return name

    def _add(self, ep, path_ptr, op_ptr, guard_ptr):
        name = ep["name"]
        if not self.has_user and ep["access"] == "signed_in":
            self.err("E406", f"endpoint {name} is signed_in but the api has no current_user", op_ptr)
        if ep["guard"] is not None and ep["access"] == "public":
            self.err("E406", f"endpoint {name} is public, so its guard cannot be checked", guard_ptr)
        key = (ep["method"], _norm(ep["path"]))
        prev = self.seen_paths.get(key)
        if prev is not None:
            self.err(
                "E405",
                f"endpoints {prev} and {name} both serve {ep['method']} {ep['path']}",
                path_ptr,
            )
        else:
            self.seen_paths[key] = name
        self.endpoints.append(ep)

    # -- sections -------------------------------------------------------

    def _missing(self):
        found = {}
        for key, code in self.section.get("not_found", {}).items():
            node = self.entity(key)
            if node is None:
                self.err("E401", f"not_found names no entity {key}", "/api/not_found/" + _esc(key))
            else:
                found[_g(node, "unique_id")] = code
        self.missing = {}
        for node in self.nodes.values():
            if _g(node, "resource_type") == "entity":
                uid = _g(node, "unique_id")
                self.missing[uid] = found.get(uid, "unknown_" + _g(node, "name").lower())

    def _user(self):
        if not self.has_user:
            return None
        text = self.section["current_user"]["entity"]
        ptr = "/api/current_user/entity"
        node = self._ref(text)
        if node is None:
            self.err("E401", f"current_user names no entity: {text}", ptr)
            return None
        cols = _g(_g(node, "primary_key"), "columns", [])
        if len(cols) != 1:
            self.err(
                "E406",
                f"{_g(node, 'name')} must have a primary key of exactly one column to be the user",
                ptr,
            )
            return None
        return {"entity": _g(node, "unique_id"), "key": _g(_find_col(node, cols[0]), "name")}

    def _type_text(self, f, value, ptr):
        text = value
        if isinstance(value, list):
            f["list"] = True
            text = value[0]
        if text in self.shape_names:
            f["shape"] = text
            return True, None
        if _SHAPE.match(text):
            self.err("E403", f"no shape named {text}", ptr)
            return False, None
        try:
            lt = self.ts.parse_type(text)
        except self.ts.TypeParseError as e:
            self.err("E404", str(e), ptr)
            return False, None
        f["type"] = self.ts.format_type(lt)
        return True, lt

    def _field_column(self, text, ptr):
        ename, cname = text.split(".", 1)
        node = self.entity(ename)
        if node is None:
            self.err("E401", f"column {text} names no entity {ename}", ptr)
            return None
        col = _find_col(node, cname)
        if col is None:
            self.err("E402", f"{ename} has no column {cname}", ptr)
        return col

    def _field(self, name, spec, ptr):
        f = {"name": name, "type": None, "shape": None, "list": False, "nullable": False,
             "required": True, "accepted_values": None, "min": None, "max": None}
        own = False
        if isinstance(spec, dict):
            f["required"] = spec.get("required", True)
            f["min"] = spec.get("min")
            f["max"] = spec.get("max")
            if "column" in spec:
                col = self._field_column(spec["column"], ptr + "/column")
                if col is None:
                    return None
                f["type"] = _g(col, "type")
                f["nullable"] = _g(col, "nullable")
                f["accepted_values"] = _g(col, "accepted_values")
                lt = self.ts.parse_type(f["type"])
            else:
                ok, lt = self._type_text(f, spec["type"], ptr + "/type")
                if not ok:
                    return None
            f["nullable"] = spec.get("nullable", f["nullable"])
            if "accepted_values" in spec:
                f["accepted_values"] = spec["accepted_values"]
                own = True
            for k in ("min", "max"):
                if k in spec and _g(lt, "name") not in _NUMERIC:
                    self.err("E404", f"field {name} has {k} but is not a number", ptr + "/" + k)
        else:
            ok, lt = self._type_text(f, spec, ptr)
            if not ok:
                return None
        tname = _g(lt, "name")
        if tname in _BAD:
            self.err("E404", f"field {name} has type {f['type']}, which the API cannot use", ptr)
        if f["accepted_values"] is not None:
            check = None
            if tname in ("string", "char"):
                check = lambda v: isinstance(v, str)
            elif tname in _INTS or (tname == "decimal" and _g(lt, "scale") == 0):
                check = lambda v: isinstance(v, int) and not isinstance(v, bool)
            elif tname == "boolean":
                check = lambda v: isinstance(v, bool)
            if check is None:
                if own:
                    self.err(
                        "E404",
                        f"field {name} cannot have accepted_values on {f['type'] or f['shape']}",
                        ptr,
                    )
                f["accepted_values"] = None
            else:
                for v in f["accepted_values"]:
                    if not check(v):
                        self.err(
                            "E404",
                            f"field {name} has accepted value {v!r}, which is not a {f['type']}",
                            ptr,
                        )
        return f

    def _shapes(self):
        shapes = []
        refs = {}
        for sname, fields in self.section.get("shapes", {}).items():
            sptr = "/api/shapes/" + _esc(sname)
            out = []
            refs[sname] = set()
            for fname, spec in fields.items():
                f = self._field(fname, spec, sptr + "/" + _esc(fname))
                if f is not None:
                    out.append(f)
                    if f["shape"] is not None:
                        refs[sname].add(f["shape"])
            shapes.append((sname, out))
        for sname in refs:
            seen = set()
            stack = list(refs[sname])
            while stack:
                n = stack.pop()
                if n not in seen:
                    seen.add(n)
                    stack.extend(refs[n])
            if sname in seen:
                self.err("E403", f"shape {sname} contains itself", "/api/shapes/" + _esc(sname))
        return shapes

    def _path(self, text, ptr):
        out = []
        lookups = []
        params = []
        ok = True
        seen = set()
        for seg in text.split("/")[1:]:
            m = _PARAM.match(seg)
            if m is None:
                out.append(seg)
                continue
            ename, cname = m.groups()
            node = self.entity(ename)
            if node is None:
                self.err("E401", f"path names no entity {ename}", ptr)
                ok = False
                continue
            if ename.lower() in seen:
                self.err("E405", f"path names entity {ename} twice", ptr)
                ok = False
                continue
            seen.add(ename.lower())
            col = _find_col(node, cname)
            if col is None:
                self.err("E402", f"{ename} has no column {cname}", ptr)
                ok = False
                continue
            if not self._is_key(node, [col]):
                self.err("E407", f"{ename}.{cname} is not by itself a key of {ename}", ptr)
            tname = self._type(col)
            if tname not in _KEY_TYPES:
                self.err(
                    "E404",
                    f"path column {ename}.{cname} has type {_g(col, 'type')}, which cannot be a path parameter",
                    ptr,
                )
            if not _NAME.match(_g(col, "name")):
                self.err("E404", f"path column {ename}.{cname} has a name the API cannot use", ptr)
            param = f"{ename}_{cname}".lower()
            out.append("{" + param + "}")
            uid = _g(node, "unique_id")
            lookups.append({"entity": uid, "missing": self.missing[uid],
                            "columns": [{"column": _g(col, "name"), "param": param}]})
            params.append(param)
            self.path_uses.append((uid, col, ptr))
        return "/" + "/".join(out), lookups, params, ok

    def _resource(self, i, res):
        rp = f"/api/resources/{i}"
        eptr = rp + "/entity"
        node = self._ref(res["entity"])
        if node is None:
            self.err("E401", f"resource names no entity: {res['entity']}", eptr)
        path, lookups, params, pok = self._path(res["path"], rp + "/path")
        rows = res["path"].count("{")
        if rows > 1:
            self.err("E409", "a resource path that names more than one row is not supported yet",
                     rp + "/path")
        res_access = res.get("access", "signed_in")
        if "owner" in res:
            self.err("E409", "owner is not supported yet", rp + "/owner")
        if res_access == "owner":
            self.err("E409", "access: owner is not supported yet", rp + "/access")
        active = []
        for op, ospec in res["operations"].items():
            optr = rp + "/operations/" + op
            if op in ("create", "update", "delete"):
                self.err("E409", f"{op} is not supported yet", optr)
                continue
            if ospec.get("access") == "owner":
                self.err("E409", "access: owner is not supported yet", optr + "/access")
                continue
            access = ospec.get("access", res_access)
            if access == "owner":
                continue
            active.append((op, ospec, optr, access))
        if node is None:
            return
        uid = _g(node, "unique_id")
        ename = _g(node, "name")
        parent = None
        if pok and lookups:
            last = lookups[-1]["entity"]
            fks = [fk for fk in _g(node, "foreign_keys") if _g(fk, "ref_unique_id") == last]
            if len(fks) != 1:
                self.err("E407",
                         f"{ename} must have exactly one foreign key to {self.names[last]}",
                         rp + "/path")
            else:
                parent = [[a, b] for a, b in zip(_g(fks[0], "columns"),
                                                 _g(fks[0], "referenced_columns"))]
        if not active:
            return

        if "columns" in res:
            returned, _ = self._resolve(
                node, [(c, f"{rp}/columns/{j}", None) for j, c in enumerate(res["columns"])])
        else:
            returned = [(c, eptr, None) for c in _g(node, "columns")
                        if _g(c, "classification") not in _HIDDEN]
        for col, ptr, _ in returned:
            cname = _g(col, "name")
            if self._type(col) in _BAD:
                self.err("E404", f"column {cname} has type {_g(col, 'type')}, which the API cannot use", ptr)
            if not _NAME.match(cname):
                self.err("E404", f"column {cname} has a name the API cannot use", ptr)
        ret_set = {_g(c, "name").lower() for c, _, _ in returned}
        self.returned.setdefault(uid, set()).update(ret_set)
        col_names = [_g(c, "name") for c, _, _ in returned]

        pk = _g(node, "primary_key")
        if "key" in res:
            kv = res["key"]
            kptr = rp + "/key"
            items = [(kv, kptr, None)] if isinstance(kv, str) else \
                [(c, f"{kptr}/{j}", None) for j, c in enumerate(kv)]
            key, kok = self._resolve(node, items)
            if kok and not self._is_key(node, [c for c, _, _ in key]):
                self.err("E407", f"key is not the primary key or a unique key of {ename}", kptr)
        else:
            if pk is None:
                self.err("E407", f"{ename} has no primary key", eptr)
            key = [(_find_col(node, c), eptr, None) for c in _g(pk, "columns", [])]
        for col, ptr, _ in key:
            cname = _g(col, "name")
            if self._type(col) not in _KEY_TYPES:
                self.err("E404",
                         f"key column {cname} has type {_g(col, 'type')}, which cannot be a path parameter",
                         ptr)
            if _g(col, "classification") in _HIDDEN and cname.lower() not in ret_set:
                self.err("E408", f"key column {cname} is {_g(col, 'classification')} and not returned", ptr)

        for op, ospec, optr, access in active:
            guard = ospec.get("guard", res.get("guard"))
            gptr = optr + "/guard" if "guard" in ospec else rp + "/guard"
            ep = {"kind": op, "method": "get", "access": access, "guard": guard,
                  "entity": uid, "columns": list(col_names),
                  "parent": None if parent is None else [list(p) for p in parent]}
            if op == "list":
                ep["path"] = path
                ep["lookups"] = list(lookups)
                ep["filters"] = self._filters(node, ospec, optr, ret_set, params)
                ep["sort"] = self._sort(node, ospec, optr, ret_set, key, pk)
                ep["page_size"] = ospec.get("page_size", 50)
            else:
                if rows:
                    self.err("E409", "get on a path that names a row is not supported yet", optr)
                    continue
                kp = [(_g(c, "name"), f"{ename}_{_g(c, 'name')}".lower()) for c, _, _ in key]
                ep["path"] = path + "".join("/{" + p + "}" for _, p in kp)
                ep["lookups"] = list(lookups) + [{
                    "entity": uid, "missing": self.missing[uid],
                    "columns": [{"column": c, "param": p} for c, p in kp]}]
            ep["name"] = self._table_name(f"{op}_{ename.lower()}")
            self._add(ep, rp + "/path", optr, gptr)

    def _filters(self, node, ospec, optr, ret_set, params):
        items = [(c, f"{optr}/filters/{j}", None) for j, c in enumerate(ospec.get("filters", []))]
        for text, ptr, _ in items:
            low = text.lower()
            if low in ("limit", "offset") or low in params:
                self.err("E405", f"filter {text} collides with a query or path parameter", ptr)
        cols, _ = self._resolve(node, items)
        out = []
        for col, ptr, _ in cols:
            cname = _g(col, "name")
            if cname.lower() not in ret_set:
                self.err("E408", f"filter column {cname} is not returned", ptr)
            if self._type(col) in _FILTER_BAD:
                self.err("E404", f"filter column {cname} has type {_g(col, 'type')}, which cannot be filtered", ptr)
            out.append(cname)
        return out

    def _sort(self, node, ospec, optr, ret_set, key, pk):
        if "sort" not in ospec:
            sort = [{"column": _g(c, "name"), "descending": False} for c, _, _ in key]
        else:
            items = []
            for j, text in enumerate(ospec["sort"]):
                d = text.startswith("-")
                items.append((text[1:] if d else text, f"{optr}/sort/{j}", d))
            cols, _ = self._resolve(node, items)
            sort = []
            for col, ptr, d in cols:
                cname = _g(col, "name")
                if cname.lower() not in ret_set:
                    self.err("E408", f"sort column {cname} is not returned", ptr)
                if self._type(col) == "json":
                    self.err("E404", f"sort column {cname} has type json, which cannot be sorted", ptr)
                sort.append({"column": cname, "descending": d})
        have = {s["column"].lower() for s in sort}
        for c in _g(pk, "columns", []):
            if c.lower() not in have:
                sort.append({"column": _g(_find_col(node, c), "name"), "descending": False})
        return sort

    def _route(self, k, route, route_names):
        rp = f"/api/routes/{k}"
        name = route["name"]
        method = route["method"]
        if name in self.table_names:
            self.err("E405", f"route {name} is named like a table endpoint", rp + "/name")
        if name in route_names:
            self.err("E405", f"two routes are named {name}", rp + "/name")
        route_names.add(name)
        path, lookups, params, _ = self._path(route["path"], rp + "/path")
        lock = None
        if "lock" in route:
            if method == "get":
                self.err("E405", f"route {name} is a get and cannot lock", rp + "/lock")
            node = self._ref(route["lock"])
            if node is None:
                self.err("E401", f"lock names no entity: {route['lock']}", rp + "/lock")
            else:
                lock = _g(node, "unique_id")
        body = route.get("body")
        if body is not None:
            if method == "get":
                self.err("E405", f"route {name} is a get and cannot have a body", rp + "/body")
            if body not in self.shape_names:
                self.err("E403", f"no shape named {body}", rp + "/body")
        response = None
        if "response" in route:
            r = route["response"]
            is_list = isinstance(r, list)
            sname = r[0] if is_list else r
            if sname not in self.shape_names:
                self.err("E403", f"no shape named {sname}", rp + "/response")
            response = {"shape": sname, "list": is_list}
        query = []
        for qname, qspec in route.get("query", {}).items():
            qptr = rp + "/query/" + _esc(qname)
            f = self._field(qname, qspec, qptr)
            if f is not None:
                if f["shape"] is not None or f["list"] or f["nullable"]:
                    self.err("E404", f"query field {qname} must be a single, non-null value", qptr)
                query.append(f)
            if qname.lower() in params:
                self.err("E405", f"query field {qname} is named like a path parameter", qptr)
        ep = {"name": name, "kind": "bound", "method": method, "path": path,
              "lookups": lookups, "access": route.get("access", "signed_in"),
              "guard": route.get("guard"), "handler": route["handler"], "lock": lock,
              "body": body, "query": query, "response": response,
              "status": route.get("status", 200), "refusals": dict(route.get("refusals", {}))}
        self._add(ep, rp + "/path", rp, rp + "/guard")

    # -- driver ---------------------------------------------------------

    def run(self):
        s = self.section
        self._missing()
        user = self._user()
        shapes = self._shapes()
        for i, res in enumerate(s.get("resources", [])):
            self._resource(i, res)
        route_names = set()
        for k, route in enumerate(s.get("routes", [])):
            self._route(k, route, route_names)
        for uid, col, ptr in self.path_uses:
            cname = _g(col, "name")
            if _g(col, "classification") in _HIDDEN and \
                    cname.lower() not in self.returned.get(uid, set()):
                self.err("E408",
                         f"path column {cname} is {_g(col, 'classification')} and returned by no resource",
                         ptr)
        self.issues.sort(key=lambda i: _order(s, i.pointer))
        if self.issues:
            return ApiResult(None, self.issues)
        at = self.at
        shapes_out = [at.Shape(name=n, fields=[at.Field(**f) for f in fs]) for n, fs in shapes]
        endpoints = []
        for e in sorted(self.endpoints, key=lambda e: _segkey(e["path"])):
            e = dict(e)
            e["lookups"] = [at.Lookup(entity=l["entity"], missing=l["missing"],
                                      columns=[dict(c) for c in l["columns"]])
                            for l in e["lookups"]]
            e["query"] = [at.Field(**f) for f in e.get("query", [])]
            endpoints.append(at.Endpoint(**e))
        api = at.Api(title=s.get("title", self.package), user=user,
                     max_body_bytes=s.get("max_body_bytes", 1048576),
                     missing=dict(self.missing), shapes=shapes_out, endpoints=endpoints)
        return ApiResult(api, [])


def compile_api(section, manifest, package, *, repo_root=None):
    at = _load(repo_root, "api-types", "api_types")
    ts = _load(repo_root, "type-system", "type_system")
    return _Compiler(section, manifest, package, at, ts).run()
