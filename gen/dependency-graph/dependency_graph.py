"""Dependency graph over a manifest: parents, children, deploy order,
foreign key cycles and bounded neighbourhoods."""

import heapq
from collections import deque


class GraphError(ValueError):
    """Raised for a unique id that is not a node of the manifest."""


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name)


def _nodes(manifest):
    return _get(manifest, "nodes") or {}


def _edges(nodes):
    """Map each node id to its sorted, distinct, in-manifest targets (no self)."""
    edges = {}
    for uid, node in nodes.items():
        targets = set()
        for fk in _get(node, "foreign_keys") or []:
            ref = _get(fk, "ref_unique_id")
            if ref in nodes and ref != uid:
                targets.add(ref)
        edges[uid] = sorted(targets)
    return edges


def _reverse(edges):
    rev = {uid: [] for uid in edges}
    for uid in sorted(edges):
        for target in edges[uid]:
            rev[target].append(uid)
    return rev


def _check(nodes, unique_id):
    if unique_id not in nodes:
        raise GraphError("unknown unique id: %s" % unique_id)


def _scc(vertices, edges):
    """Iterative Tarjan. Returns a map vertex -> component index."""
    index = {}
    low = {}
    on_stack = set()
    stack = []
    comp = {}
    counter = 0
    comp_count = 0
    for root in sorted(vertices):
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter([t for t in edges[root] if t in vertices]))]
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter([t for t in edges[w] if t in vertices])))
                    advanced = True
                    break
                if w in on_stack:
                    low[v] = min(low[v], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[v])
            if low[v] == index[v]:
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp[w] = comp_count
                    if w == v:
                        break
                comp_count += 1
    return comp


def parents(manifest, unique_id):
    nodes = _nodes(manifest)
    _check(nodes, unique_id)
    return list(_edges(nodes)[unique_id])


def children(manifest, unique_id):
    nodes = _nodes(manifest)
    _check(nodes, unique_id)
    return list(_reverse(_edges(nodes))[unique_id])


def deploy_order(manifest):
    nodes = _nodes(manifest)
    edges = _edges(nodes)
    entities = set(
        uid for uid, node in nodes.items() if _get(node, "resource_type") == "entity"
    )
    comp = _scc(entities, edges)

    members = {}
    for uid in entities:
        members.setdefault(comp[uid], []).append(uid)
    for c in members:
        members[c].sort()

    deps = {c: set() for c in members}
    dependents = {c: set() for c in members}
    for uid in entities:
        for target in edges[uid]:
            if target in entities and comp[target] != comp[uid]:
                deps[comp[uid]].add(comp[target])
                dependents[comp[target]].add(comp[uid])

    remaining = {c: len(deps[c]) for c in members}
    heap = [(members[c][0], c) for c in members if remaining[c] == 0]
    heapq.heapify(heap)
    order = []
    while heap:
        _, c = heapq.heappop(heap)
        order.extend(members[c])
        for d in dependents[c]:
            remaining[d] -= 1
            if remaining[d] == 0:
                heapq.heappush(heap, (members[d][0], d))
    return order


def cyclic_foreign_keys(manifest):
    nodes = _nodes(manifest)
    edges = _edges(nodes)
    comp = _scc(set(nodes), edges)
    result = []
    for uid, node in nodes.items():
        for fk in _get(node, "foreign_keys") or []:
            ref = _get(fk, "ref_unique_id")
            if ref in nodes and ref != uid and comp[ref] == comp[uid]:
                result.append((uid, _get(fk, "name")))
    return sorted(result)


def _reach(starts, adjacency, limit, found):
    depth = {s: 0 for s in starts}
    queue = deque(starts)
    while queue:
        v = queue.popleft()
        if limit is not None and depth[v] >= limit:
            continue
        for w in adjacency[v]:
            if w not in depth:
                depth[w] = depth[v] + 1
                found.add(w)
                queue.append(w)


def neighborhood(manifest, unique_ids, *, up=0, down=0):
    nodes = _nodes(manifest)
    for uid in unique_ids:
        _check(nodes, uid)
    edges = _edges(nodes)
    starts = sorted(set(unique_ids))
    found = set(starts)
    _reach(starts, edges, up, found)
    _reach(starts, _reverse(edges), down, found)
    return sorted(found)
