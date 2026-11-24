"""Dependency graph over a manifest: parents, children, deploy order,
foreign key cycles and bounded neighbourhoods."""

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


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _nodes(manifest):
    return _get(manifest, "nodes") or {}


def _edges(nodes):
    """Map each node id to the sorted distinct ids it references."""
    adj = {}
    for uid, node in nodes.items():
        targets = set()
        for fk in _get(node, "foreign_keys") or []:
            ref = _get(fk, "ref_unique_id")
            if ref != uid and ref in nodes:
                targets.add(ref)
        adj[uid] = sorted(targets)
    return adj


def _reverse(adj):
    rev = {uid: [] for uid in adj}
    for uid in adj:
        for t in adj[uid]:
            rev[t].append(uid)
    for uid in rev:
        rev[uid].sort()
    return rev


def _check(nodes, uid):
    if uid not in nodes:
        raise GraphError("unknown unique id: %s" % (uid,))


def _sccs(vertices, adj):
    """Iterative Tarjan. Returns a dict vertex -> component index."""
    index = {}
    low = {}
    on_stack = set()
    stack = []
    comp = {}
    counter = 0
    ncomp = 0
    for root in vertices:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(adj[root]))]
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(adj[w])))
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
                    comp[w] = ncomp
                    if w == v:
                        break
                ncomp += 1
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
    entities = sorted(
        uid for uid, n in nodes.items() if _get(n, "resource_type") == "entity"
    )
    entity_set = set(entities)
    full = _edges(nodes)
    adj = {uid: [t for t in full[uid] if t in entity_set] for uid in entities}
    comp = _sccs(entities, adj)

    members = {}
    for uid in entities:
        members.setdefault(comp[uid], []).append(uid)

    prereqs = {c: set() for c in members}
    dependents = {c: set() for c in members}
    for uid in entities:
        cu = comp[uid]
        for t in adj[uid]:
            ct = comp[t]
            if ct != cu:
                prereqs[cu].add(ct)
                dependents[ct].add(cu)

    remaining = {c: len(p) for c, p in prereqs.items()}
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
    vertices = sorted(nodes)
    adj = _edges(nodes)
    comp = _sccs(vertices, adj)
    result = []
    for uid in vertices:
        for fk in _get(nodes[uid], "foreign_keys") or []:
            ref = _get(fk, "ref_unique_id")
            if ref != uid and ref in nodes and comp[ref] == comp[uid]:
                result.append((uid, _get(fk, "name")))
    result.sort()
    return result


def _reach(starts, adj, limit):
    seen = set(starts)
    queue = deque((s, 0) for s in starts)
    while queue:
        v, depth = queue.popleft()
        if limit is not None and depth >= limit:
            continue
        for w in adj[v]:
            if w not in seen:
                seen.add(w)
                queue.append((w, depth + 1))
    return seen


def neighborhood(manifest, unique_ids, *, up=0, down=0):
    nodes = _nodes(manifest)
    for uid in unique_ids:
        _check(nodes, uid)
    adj = _edges(nodes)
    rev = _reverse(adj)
    starts = set(unique_ids)
    result = set(starts)
    result |= _reach(starts, adj, up)
    result |= _reach(starts, rev, down)
    return sorted(result)
