"""Selector engine: dbt-style --select / --exclude evaluation over a manifest."""

import importlib.util
import os
import re
import sys
from fnmatch import fnmatchcase
from pathlib import Path

__all__ = ["select", "SelectorError"]

_METHODS = (None, "tag", "path", "package", "schema", "subject_area",
            "source", "resource_type", "state")
_STATES = ("new", "modified")
_RESOURCE_TYPES = ("entity", "source")


class SelectorError(ValueError):
    """Raised for a malformed or unusable selector atom."""


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    for parent in Path(__file__).resolve().parents:
        if parent.name == "gen":
            return parent.parent
    return Path(__file__).resolve().parent


def _load(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(str(_tool_root()), "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    if os.path.isfile(flat):
        spec = importlib.util.spec_from_file_location(module_name, flat)
    else:
        pkg_dir = os.path.join(base, module_name)
        spec = importlib.util.spec_from_file_location(
            module_name, os.path.join(pkg_dir, "__init__.py"),
            submodule_search_locations=[pkg_dir])
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class _Atom:
    __slots__ = ("text", "at", "up", "down", "method", "value")

    def __init__(self, text, at, up, down, method, value):
        self.text = text
        self.at = at
        self.up = up
        self.down = down
        self.method = method
        self.value = value


_ABSENT = object()


def _hops(digits):
    return int(digits) if digits else None


def _parse_atom(text):
    rest = text
    at = False
    up = _ABSENT
    down = _ABSENT
    if rest.startswith("@"):
        at = True
        rest = rest[1:]
    else:
        m = re.match(r"(\d*)\+", rest)
        if m:
            up = _hops(m.group(1))
            rest = rest[m.end():]
    m = re.search(r"\+(\d*)$", rest)
    if m:
        down = _hops(m.group(1))
        rest = rest[:m.start()]
    if "+" in rest or "@" in rest:
        raise SelectorError(f"malformed graph operator in selector atom '{text}'")
    method = None
    value = rest
    if ":" in rest:
        method, value = rest.split(":", 1)
    if method not in _METHODS:
        raise SelectorError(f"unknown selector method in atom '{text}'")
    if value == "":
        raise SelectorError(f"empty selector value in atom '{text}'")
    if method == "state" and value not in _STATES:
        raise SelectorError(f"invalid state value in atom '{text}'")
    if method == "resource_type" and value not in _RESOURCE_TYPES:
        raise SelectorError(f"invalid resource_type value in atom '{text}'")
    return _Atom(text, at, up, down, method, value)


def _parse(selection):
    terms = []
    for element in selection or []:
        for term in element.split():
            terms.append([_parse_atom(a) for a in term.split(",")])
    return terms


def _match(pattern, text):
    return text is not None and fnmatchcase(str(text).lower(), pattern.lower())


class _Context:
    def __init__(self, manifest, previous, repo_root):
        self.manifest = manifest
        self.previous = previous
        self.repo_root = repo_root
        self.nodes = _get(manifest, "nodes")
        self._diff = None
        self._graph = None

    def diff(self):
        if self._diff is None:
            state_compare = _load(self.repo_root, "state-compare", "state_compare")
            result = state_compare.compare(self.manifest, self.previous,
                                           repo_root=self.repo_root)
            self._diff = (set(_get(result, "new")), set(_get(result, "modified")))
        return self._diff

    def neighborhood(self, ids, up=0, down=0):
        if self._graph is None:
            self._graph = _load(self.repo_root, "dependency-graph", "dependency_graph")
        return set(self._graph.neighborhood(self.manifest, sorted(ids),
                                            up=up, down=down))


def _node_matches(atom, node):
    method = atom.method
    value = atom.value
    if method is None:
        name = _get(node, "name")
        return _match(value, name) or _match(
            value, f"{_get(node, 'package')}.{name}")
    if method == "tag":
        return any(_match(value, t) for t in _get(node, "tags"))
    if method == "path":
        prefix = value.rstrip("/")
        path = _get(node, "original_file_path")
        return _match(prefix, path) or _match(prefix + "/*", path)
    if method == "source":
        source_name = _get(node, "source_name")
        return _get(node, "resource_type") == "source" and (
            _match(value, source_name)
            or _match(value, f"{source_name}.{_get(node, 'name')}"))
    if method == "resource_type":
        return _get(node, "resource_type") == value
    return _match(value, _get(node, method))


def _eval_atom(atom, ctx):
    if atom.method == "state":
        new, modified = ctx.diff()
        base = set(new) if atom.value == "new" else new | modified
        base &= set(ctx.nodes)
    else:
        base = {uid for uid, node in ctx.nodes.items() if _node_matches(atom, node)}
    result = set(base)
    if atom.at:
        kids = ctx.neighborhood(base, down=None)
        result |= kids | ctx.neighborhood(kids, up=None)
    if atom.up is not _ABSENT:
        result |= ctx.neighborhood(base, up=atom.up)
    if atom.down is not _ABSENT:
        result |= ctx.neighborhood(base, down=atom.down)
    return result


def _eval(terms, ctx):
    result = set()
    for atoms in terms:
        term_result = _eval_atom(atoms[0], ctx)
        for atom in atoms[1:]:
            term_result &= _eval_atom(atom, ctx)
        result |= term_result
    return result


def select(manifest, select=None, exclude=None, *, previous=None, repo_root=None):
    select_terms = _parse(select)
    exclude_terms = _parse(exclude)
    if previous is None:
        for atoms in select_terms + exclude_terms:
            for atom in atoms:
                if atom.method == "state":
                    raise SelectorError(
                        f"state selection requires --state (atom '{atom.text}')")
    ctx = _Context(manifest, previous, repo_root)
    if select_terms:
        chosen = _eval(select_terms, ctx)
    else:
        chosen = set(ctx.nodes)
    chosen -= _eval(exclude_terms, ctx)
    return sorted(chosen)
