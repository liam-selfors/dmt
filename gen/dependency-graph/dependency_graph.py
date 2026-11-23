"""Dependency graph over a manifest: parents, children, deploy order,
cyclic foreign keys and bounded neighbourhoods.

Standard library only; pure functions; iterative algorithms.
"""

import heapq
from collections import deque

__all__ = [
    "GraphError",
    "parents",
    "children",
    "deploy_order",
    "cyclic_foreign_keys",
    "neighborhood",
]


class GraphError(ValueError):
    """Raised for a unique id that is not a node of the manifest."""


def _nodes(manifest):
    return manifest.nodes


def _edges(manifest):
    """Map each node id to the sorted distinct ids it has an edge to."""
    nodes = _nodes(manifest)
    out = {}
    for uid, node in nodes.items():
        targets = set()
        for fk in node.foreign_keys:
            ref = fk.ref_unique_id
            if ref in nodes and ref != uid:
                targets.add(ref)
        out[uid] = sorted(targets)
    return out


def _reverse(edges):
    rev = {uid: [] for uid in edges}
    for uid in sorted(edges):
        for target in edges[uid]:
            rev[target].append(uid)
    return rev


def _check(manifest, unique_id):
    if unique_id not in _nodes(manifest):
        raise GraphError("unknown unique id: %s" % unique_id)


def parents(manifest, unique_id):
    _check(manifest, unique_id)
    return list(_edges(manifest)[unique_id])


def children(manifest, unique_id):
    _check(manifest, unique_id)
    return sorted(_reverse(_edges(manifest))[unique_id])


def _scc(edges):
    """Iterative Tarjan. Returns a dict mapping node id to component index."""
    index = {}
    low = {}
    on_stack = set()
    stack = []
    comp = {}
    counter = 0
    comp_count = 0
    for root in sorted(edges):
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(edges[root]))]
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(edges[w])))
                    advanced = True
                    break
                if w in on_stack and index[w] < low[v]:
                    low[v] = index[w]
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                if low[v] < low[parent]:
                    low[parent] = low[v]
            if low[v] == index[v]:
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp[w] = comp_count
                    if w == v:
                        break
                comp_count += 1
    return comp


def deploy_order(manifest):
    nodes = _nodes(manifest)
    all_edges = _edges(manifest)
    entities = {uid for uid, n in nodes.items() if n.resource_type == "entity"}
    edges = {
        uid: [t for t in all_edges[uid] if t in entities] for uid in entities
    }
    comp = _scc(edges)

    members = {}
    for uid in sorted(entities):
        members.setdefault(comp[uid], []).append(uid)

    deps = {c: set() for c in members}
    dependents = {c: set() for c in members}
    for uid in entities:
        cu = comp[uid]
        for t in edges[uid]:
            ct = comp[t]
            if ct != cu:
                deps[cu].add(ct)
                dependents[ct].add(cu)

    remaining = {c: len(deps[c]) for c in members}
    ready_cycles = []
    ready_single = []

    def push(c):
        entry = (members[c][0], c)
        if len(members[c]) > 1:
            heapq.heappush(ready_cycles, entry)
        else:
            heapq.heappush(ready_single, entry)

    for c in members:
        if remaining[c] == 0:
            push(c)

    order = []
    while ready_cycles or ready_single:
        if ready_cycles:
            _, c = heapq.heappop(ready_cycles)
        else:
            _, c = heapq.heappop(ready_single)
        order.extend(members[c])
        for d in dependents[c]:
            remaining[d] -= 1
            if remaining[d] == 0:
                push(d)
    return order


def cyclic_foreign_keys(manifest):
    nodes = _nodes(manifest)
    comp = _scc(_edges(manifest))
    result = []
    for uid, node in nodes.items():
        for fk in node.foreign_keys:
            ref = fk.ref_unique_id
            if ref in nodes and ref != uid and comp[ref] == comp[uid]:
                result.append((uid, fk.name))
    return sorted(result)


def _reach(adjacency, starts, limit, seen):
    frontier = deque((s, 0) for s in starts)
    visited = set(starts)
    while frontier:
        v, depth = frontier.popleft()
        if limit is not None and depth >= limit:
            continue
        for w in adjacency[v]:
            if w not in visited:
                visited.add(w)
                seen.add(w)
                frontier.append((w, depth + 1))


def neighborhood(manifest, unique_ids, *, up=0, down=0):
    for uid in unique_ids:
        _check(manifest, uid)
    edges = _edges(manifest)
    rev = _reverse(edges)
    starts = list(dict.fromkeys(unique_ids))
    seen = set(starts)
    _reach(edges, starts, up, seen)
    _reach(rev, starts, down, seen)
    return sorted(seen)
