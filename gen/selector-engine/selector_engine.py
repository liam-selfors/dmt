"""Selector engine: dbt-style --select / --exclude evaluation over a manifest."""

import fnmatch
import importlib.util
import os
import re
import sys

__all__ = ["select", "SelectorError"]


class SelectorError(ValueError):
    """Raised for a malformed selector atom or an unusable state selection."""


_METHODS = (
    "tag",
    "path",
    "package",
    "schema",
    "subject_area",
    "source",
    "resource_type",
    "state",
)

_PREFIX_RE = re.compile(r"^(\d*)\+")
_SUFFIX_RE = re.compile(r"\+(\d*)$")


# --------------------------------------------------------------------------
# dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, modname, repo_root):
    dirs = []
    if repo_root is not None:
        dirs.append(os.path.join(repo_root, "gen", slug))
    root = _tool_root()
    if root is not None:
        dirs.append(os.path.join(root, "gen", slug))
    base = next(d for d in dirs if os.path.isdir(d))
    candidates = (
        os.path.join(base, modname + ".py"),
        os.path.join(base, modname, "__init__.py"),
    )
    path = next(c for c in candidates if os.path.isfile(c))
    real = os.path.realpath(path)
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------

def _parse_atom(atom):
    rest = atom
    at = False
    up = 0
    down = 0
    if rest.startswith("@"):
        at = True
        rest = rest[1:]
    else:
        m = _PREFIX_RE.match(rest)
        if m:
            up = int(m.group(1)) if m.group(1) else None
            rest = rest[m.end():]
    m = _SUFFIX_RE.search(rest)
    if m:
        down = int(m.group(1)) if m.group(1) else None
        rest = rest[:m.start()]
    if rest.startswith("+") or rest.startswith("@") or rest.endswith("+"):
        raise SelectorError(f"malformed graph operator in selector atom {atom!r}")
    method = None
    value = rest
    if ":" in rest:
        method, value = rest.split(":", 1)
        if method not in _METHODS:
            raise SelectorError(f"unknown selector method {method!r} in atom {atom!r}")
    if value == "":
        raise SelectorError(f"empty selector value in atom {atom!r}")
    if method == "state" and value not in ("new", "modified"):
        raise SelectorError(
            f"state value must be 'new' or 'modified' in atom {atom!r}"
        )
    if method == "resource_type" and value not in ("entity", "source"):
        raise SelectorError(
            f"resource_type value must be 'entity' or 'source' in atom {atom!r}"
        )
    return {
        "atom": atom,
        "at": at,
        "up": up,
        "down": down,
        "method": method,
        "value": value,
    }


def _parse_selection(elements):
    terms = []
    for element in elements or []:
        for term in element.split():
            terms.append([_parse_atom(a) for a in term.split(",")])
    return terms


# --------------------------------------------------------------------------
# matching
# --------------------------------------------------------------------------

def _match(text, pattern):
    if text is None:
        return False
    return fnmatch.fnmatchcase(str(text).lower(), pattern.lower())


def _node_matches(node, method, value):
    if method is None:
        name = _get(node, "name")
        package = _get(node, "package")
        return _match(name, value) or _match(f"{package}.{name}", value)
    if method == "tag":
        return any(_match(t, value) for t in (_get(node, "tags") or []))
    if method == "path":
        p = value.rstrip("/")
        ofp = _get(node, "original_file_path")
        return _match(ofp, p) or _match(ofp, p + "/*")
    if method == "source":
        if _get(node, "resource_type") != "source":
            return False
        source_name = _get(node, "source_name")
        return _match(source_name, value) or _match(
            f"{source_name}.{_get(node, 'name')}", value
        )
    if method == "resource_type":
        return _get(node, "resource_type") == value
    return _match(_get(node, method), value)


class _Context:
    def __init__(self, manifest, previous, repo_root):
        self.manifest = manifest
        self.previous = previous
        self.repo_root = repo_root
        self.nodes = _get(manifest, "nodes") or {}
        self._graph = None
        self._diff = None

    def graph(self):
        if self._graph is None:
            self._graph = _load("dependency-graph", "dependency_graph", self.repo_root)
        return self._graph

    def diff(self):
        if self._diff is None:
            sc = _load("state-compare", "state_compare", self.repo_root)
            self._diff = sc.compare(self.manifest, self.previous, repo_root=self.repo_root)
        return self._diff

    def neighborhood(self, ids, up=0, down=0):
        result = self.graph().neighborhood(self.manifest, sorted(ids), up=up, down=down)
        return set(result)


def _criterion_set(ctx, parsed):
    method = parsed["method"]
    value = parsed["value"]
    if method == "state":
        diff = ctx.diff()
        ids = set(_get(diff, "new") or ())
        if value == "modified":
            ids |= set(_get(diff, "modified") or ())
        return ids
    return {uid for uid, node in ctx.nodes.items() if _node_matches(node, method, value)}


def _atom_set(ctx, parsed):
    base = _criterion_set(ctx, parsed)
    result = set(base)
    if parsed["at"]:
        kids = ctx.neighborhood(base, down=None)
        result |= ctx.neighborhood(kids, up=None)
    if parsed["up"] != 0 or parsed["down"] != 0:
        result |= ctx.neighborhood(base, up=parsed["up"], down=parsed["down"])
    return result


def _selection_set(ctx, terms):
    result = set()
    for term in terms:
        term_ids = None
        for parsed in term:
            ids = _atom_set(ctx, parsed)
            term_ids = ids if term_ids is None else (term_ids & ids)
        result |= term_ids
    return result


# --------------------------------------------------------------------------
# public API
# --------------------------------------------------------------------------

def select(manifest, select=None, exclude=None, *, previous=None, repo_root=None):
    select_terms = _parse_selection(select)
    exclude_terms = _parse_selection(exclude)
    if previous is None:
        for term in select_terms + exclude_terms:
            for parsed in term:
                if parsed["method"] == "state":
                    raise SelectorError(
                        f"state selection requires --state (atom {parsed['atom']!r})"
                    )
    ctx = _Context(manifest, previous, repo_root)
    if not select:
        result = set(ctx.nodes.keys())
    else:
        result = _selection_set(ctx, select_terms)
    result -= _selection_set(ctx, exclude_terms)
    return sorted(result)
