"""Selector engine: evaluates dbt-style --select / --exclude expressions."""

import fnmatch
import importlib.util
import os
import re
import sys

__all__ = ["select", "SelectorError"]


class SelectorError(ValueError):
    """Raised for a malformed selector or an unsatisfiable state selection."""


_METHODS = {
    "tag",
    "path",
    "package",
    "schema",
    "subject_area",
    "source",
    "resource_type",
    "state",
}

_ATOM_RE = re.compile(r"^(?:(?P<up>\d*)\+|(?P<at>@))?(?P<crit>[^+@]*)(?:\+(?P<down>\d*))?$")

_LOADED = {}


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(repo_root, slug, modname):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, modname, "__init__.py")
    if os.path.isfile(pkg_init):
        path = os.path.abspath(pkg_init)
        spec = importlib.util.spec_from_file_location(
            modname, path, submodule_search_locations=[os.path.dirname(path)]
        )
    else:
        path = os.path.abspath(os.path.join(base, modname + ".py"))
        spec = importlib.util.spec_from_file_location(modname, path)
    if path in _LOADED:
        return _LOADED[path]
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    _LOADED[path] = mod
    return mod


def _n(text):
    if text == "":
        return None
    return int(text)


def _parse_atom(atom):
    m = _ATOM_RE.match(atom)
    if m is None:
        raise SelectorError("malformed selector operator in %r" % atom)
    crit = m.group("crit")
    if ":" in crit:
        method, value = crit.split(":", 1)
        if method not in _METHODS:
            raise SelectorError("unknown selector method in %r" % atom)
    else:
        method, value = None, crit
    if value == "":
        raise SelectorError("empty selector value in %r" % atom)
    if method == "state" and value not in ("new", "modified"):
        raise SelectorError("invalid state value in %r" % atom)
    if method == "resource_type" and value not in ("entity", "source"):
        raise SelectorError("invalid resource_type value in %r" % atom)
    up = m.group("up")
    down = m.group("down")
    return {
        "method": method,
        "value": value,
        "up": up is not None,
        "up_n": _n(up) if up is not None else None,
        "at": m.group("at") is not None,
        "down": down is not None,
        "down_n": _n(down) if down is not None else None,
    }


def _parse(elements):
    terms = []
    for element in elements or []:
        for term in element.split():
            terms.append([_parse_atom(a) for a in term.split(",")])
    return terms


def _match(pattern, text):
    if text is None:
        return False
    return fnmatch.fnmatchcase(str(text).lower(), pattern.lower())


class _Ctx(object):
    def __init__(self, manifest, previous, repo_root):
        self.manifest = manifest
        self.previous = previous
        self.repo_root = repo_root
        self.nodes = _get(manifest, "nodes") or {}
        self._state = None
        self._graph = None

    def state(self):
        if self._state is None:
            sc = _load(self.repo_root, "state-compare", "state_compare")
            diff = sc.compare(self.manifest, self.previous, repo_root=self.repo_root)
            new = set(_get(diff, "new") or ())
            modified = set(_get(diff, "modified") or ())
            self._state = (new, new | modified)
        return self._state

    def neighborhood(self, ids, up=0, down=0):
        if self._graph is None:
            self._graph = _load(self.repo_root, "dependency-graph", "dependency_graph")
        return set(self._graph.neighborhood(self.manifest, sorted(ids), up=up, down=down))


def _node_matches(ctx, uid, node, method, value):
    if method is None:
        name = _get(node, "name")
        return _match(value, name) or _match(value, "%s.%s" % (_get(node, "package"), name))
    if method == "tag":
        return any(_match(value, t) for t in (_get(node, "tags") or []))
    if method == "path":
        v = value.rstrip("/")
        ofp = _get(node, "original_file_path")
        return _match(v, ofp) or _match(v + "/*", ofp)
    if method in ("package", "schema", "subject_area"):
        return _match(value, _get(node, method))
    if method == "source":
        if _get(node, "resource_type") != "source":
            return False
        sname = _get(node, "source_name")
        return _match(value, sname) or _match(value, "%s.%s" % (sname, _get(node, "name")))
    if method == "resource_type":
        return _get(node, "resource_type") == value
    new, modified = ctx.state()
    return uid in (new if value == "new" else modified)


def _eval_atom(ctx, atom):
    matched = set(
        uid
        for uid, node in ctx.nodes.items()
        if _node_matches(ctx, uid, node, atom["method"], atom["value"])
    )
    result = set(matched)
    if atom["up"]:
        result |= ctx.neighborhood(matched, up=atom["up_n"])
    if atom["at"]:
        kids = ctx.neighborhood(matched, down=None)
        result |= kids
        result |= ctx.neighborhood(kids, up=None)
    if atom["down"]:
        result |= ctx.neighborhood(matched, down=atom["down_n"])
    return result


def _eval_terms(ctx, terms):
    out = set()
    for term in terms:
        acc = None
        for atom in term:
            r = _eval_atom(ctx, atom)
            acc = r if acc is None else acc & r
        out |= acc
    return out


def select(manifest, select=None, exclude=None, *, previous=None, repo_root=None):
    select_terms = _parse(select)
    exclude_terms = _parse(exclude)
    if previous is None:
        for term in select_terms + exclude_terms:
            for atom in term:
                if atom["method"] == "state":
                    raise SelectorError("state selection requires --state")
    ctx = _Ctx(manifest, previous, repo_root)
    if not select:
        result = set(ctx.nodes.keys())
    else:
        result = _eval_terms(ctx, select_terms)
    result -= _eval_terms(ctx, exclude_terms)
    return sorted(result)
