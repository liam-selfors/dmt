"""Dependency graph over a dmt manifest.

Each node depends on the nodes its foreign keys reference. Provides
parents/children, a parents-first deploy order tolerant of foreign key
cycles, cyclic foreign key detection and bounded neighbourhoods.
Standard library only; all algorithms are iterative.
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


def _forward(manifest):
    """Map each node id to the sorted unique ids it has an edge to."""
    nodes = manifest.nodes
    adj = {}
    for uid, node in nodes.items():
        targets = set()
        for fk in node.foreign_keys:
            ref = fk.ref_unique_id
            if ref in nodes and ref != uid:
                targets.add(ref)
        adj[uid] = sorted(targets)
    return adj


def _backward(forward):
    """Map each node id to the sorted unique ids with an edge to it."""
    back = {uid: [] for uid in forward}
    for uid in sorted(forward):
        for ref in forward[uid]:
            back[ref].append(uid)
    return back


def _check(manifest, unique_id):
    if unique_id not in manifest.nodes:
        raise GraphError("unknown node: %s" % unique_id)


def _components(vertices, adj):
    """Iterative Tarjan SCC. Returns a dict vertex -> component index."""
    index = {}
    low = {}
    on_stack = set()
    stack = []
    comp = {}
    counter = 0
    comp_count = 0
    for root in vertices:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(adj[root]))]
        while work:
            node, it = work[-1]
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
                if w in on_stack:
                    low[node] = min(low[node], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp[w] = comp_count
                    if w == node:
                        break
                comp_count += 1
    return comp


def parents(manifest, unique_id):
    _check(manifest, unique_id)
    return list(_forward(manifest)[unique_id])


def children(manifest, unique_id):
    _check(manifest, unique_id)
    return list(_backward(_forward(manifest))[unique_id])


def deploy_order(manifest):
    full = _forward(manifest)
    entities = sorted(
        uid for uid, node in manifest.nodes.items()
        if node.resource_type == "entity"
    )
    entity_set = set(entities)
    adj = {uid: [r for r in full[uid] if r in entity_set] for uid in entities}
    comp = _components(entities, adj)

    members = {}
    for uid in entities:
        members.setdefault(comp[uid], []).append(uid)

    pending = {cid: 0 for cid in members}
    dependents = {cid: [] for cid in members}
    for cid, mem in members.items():
        prereqs = set()
        for uid in mem:
            for ref in adj[uid]:
                rc = comp[ref]
                if rc != cid:
                    prereqs.add(rc)
        pending[cid] = len(prereqs)
        for rc in prereqs:
            dependents[rc].append(cid)

    heap = [(mem[0], cid) for cid, mem in members.items() if pending[cid] == 0]
    heapq.heapify(heap)
    order = []
    while heap:
        _, cid = heapq.heappop(heap)
        order.extend(members[cid])
        for dc in dependents[cid]:
            pending[dc] -= 1
            if pending[dc] == 0:
                heapq.heappush(heap, (members[dc][0], dc))
    return order


def cyclic_foreign_keys(manifest):
    nodes = manifest.nodes
    adj = _forward(manifest)
    comp = _components(sorted(adj), adj)
    result = []
    for uid, node in nodes.items():
        for fk in node.foreign_keys:
            ref = fk.ref_unique_id
            if ref in nodes and ref != uid and comp[ref] == comp[uid]:
                result.append((uid, fk.name))
    return sorted(result)


def _reach(starts, adj, limit, seen):
    frontier = deque((s, 0) for s in starts)
    visited = set(starts)
    while frontier:
        node, depth = frontier.popleft()
        if limit is not None and depth >= limit:
            continue
        for nxt in adj[node]:
            if nxt not in visited:
                visited.add(nxt)
                seen.add(nxt)
                frontier.append((nxt, depth + 1))


def neighborhood(manifest, unique_ids, *, up=0, down=0):
    for uid in unique_ids:
        _check(manifest, uid)
    forward = _forward(manifest)
    backward = _backward(forward)
    seen = set(unique_ids)
    _reach(unique_ids, forward, up, seen)
    _reach(unique_ids, backward, down, seen)
    return sorted(seen)
