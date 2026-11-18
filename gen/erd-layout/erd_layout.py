"""ERD layout: deterministic layered layout with orthogonal edge routes."""

from fractions import Fraction

NODE_WIDTH = 240
HEADER = 28
COLUMN_HEIGHT = 18
BOTTOM_PADDING = 8
LAYER_GAP = 120
NODE_GAP = 40
COMPONENT_GAP = 80


def node_size(node, column_mode):
    columns = node["columns"]
    if column_mode == "all":
        k = len(columns)
    elif column_mode == "keys":
        k = sum(1 for c in columns if c["pk"] or c["fk"] or c["unique"])
    else:
        k = 0
    return (NODE_WIDTH, HEADER + BOTTOM_PADDING + COLUMN_HEIGHT * k)


def _sccs(ids, succ):
    """Iterative Tarjan; SCCs are emitted after all SCCs they reach."""
    index = {}
    low = {}
    on_stack = set()
    stack = []
    result = []
    counter = 0
    for root in ids:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, iter(succ[root]))]
        while work:
            v, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, iter(succ[w])))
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
                members = []
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    members.append(w)
                    if w == v:
                        break
                result.append(members)
    return result


def _assign_layers(ids, succ):
    sccs = _sccs(ids, succ)
    comp_of = {}
    for ci, members in enumerate(sccs):
        for v in members:
            comp_of[v] = ci
    scc_layer = []
    for ci, members in enumerate(sccs):
        scc_layer.append(max(
            (scc_layer[comp_of[t]] + 1
             for v in members for t in succ[v] if comp_of[t] != ci),
            default=0,
        ))
    return {v: scc_layer[comp_of[v]] for v in ids}


def _weak_components(ids, undirected):
    seen = set()
    comps = []
    for start in ids:
        if start in seen:
            continue
        seen.add(start)
        members = [start]
        queue = [start]
        while queue:
            v = queue.pop()
            for w in undirected[v]:
                if w not in seen:
                    seen.add(w)
                    members.append(w)
                    queue.append(w)
        comps.append((start, sorted(members)))
    comps.sort(key=lambda c: (-len(c[1]), c[0]))
    return [members for _, members in comps]


def _reorder(layer_nodes, ref_nodes, layer, ref_layer, neighbours):
    ref_pos = {v: i for i, v in enumerate(ref_nodes)}
    keyed = []
    for i, v in enumerate(layer_nodes):
        positions = [ref_pos[w] for w in neighbours[v] if layer[w] == ref_layer]
        if positions:
            bary = Fraction(sum(positions), len(positions))
        else:
            bary = Fraction(i)
        keyed.append((bary, i, v))
    keyed.sort(key=lambda t: (t[0], t[1]))
    return [v for _, _, v in keyed]


def _layout_component(members, layer, sizes, neighbours, direction):
    count = max(layer[v] for v in members) + 1
    layers = [[] for _ in range(count)]
    for v in members:
        layers[layer[v]].append(v)

    for sweep in range(4):
        if sweep % 2 == 0:
            for i in range(1, count):
                layers[i] = _reorder(layers[i], layers[i - 1], layer, i - 1, neighbours)
        else:
            for i in range(count - 2, -1, -1):
                layers[i] = _reorder(layers[i], layers[i + 1], layer, i + 1, neighbours)

    positions = {}
    if direction == "LR":
        extents = [
            sum(sizes[v][1] for v in nodes) + NODE_GAP * (len(nodes) - 1)
            for nodes in layers
        ]
        tallest = max(extents)
        for i, nodes in enumerate(layers):
            x = i * (NODE_WIDTH + LAYER_GAP)
            y = (tallest - extents[i]) // 2
            for v in nodes:
                w, h = sizes[v]
                positions[v] = (x, y, w, h, i)
                y += h + NODE_GAP
        width = NODE_WIDTH * count + LAYER_GAP * (count - 1)
        height = tallest
    else:
        extents = [
            NODE_WIDTH * len(nodes) + NODE_GAP * (len(nodes) - 1)
            for nodes in layers
        ]
        widest = max(extents)
        y = 0
        for i, nodes in enumerate(layers):
            x = (widest - extents[i]) // 2
            for v in nodes:
                w, h = sizes[v]
                positions[v] = (x, y, w, h, i)
                x += w + NODE_GAP
            y += max(sizes[v][1] for v in nodes) + LAYER_GAP
        width = widest
        height = y - LAYER_GAP
    return positions, width, height


def _route(s, t, same_node, same_layer, direction):
    sx, sy, sw, sh = s
    tx, ty, tw, th = t
    scx, scy = sx + sw // 2, sy + sh // 2
    tcx, tcy = tx + tw // 2, ty + th // 2
    if direction == "LR":
        if same_node:
            return [[sx + sw, scy - sh // 4], [sx + sw + 40, scy - sh // 4],
                    [sx + sw + 40, scy + sh // 4], [sx + sw, scy + sh // 4]]
        if same_layer:
            m = sx + sw + 20
            return [[sx + sw, scy], [m, scy], [m, tcy], [tx + tw, tcy]]
        m = (sx + tx + tw) // 2
        return [[sx, scy], [m, scy], [m, tcy], [tx + tw, tcy]]
    if same_node:
        return [[scx - sw // 4, sy + sh], [scx - sw // 4, sy + sh + 40],
                [scx + sw // 4, sy + sh + 40], [scx + sw // 4, sy + sh]]
    if same_layer:
        m = sy + sh + 20
        return [[scx, sy + sh], [scx, m], [tcx, m], [tcx, ty + th]]
    m = (sy + ty + th) // 2
    return [[scx, sy], [scx, m], [tcx, m], [tcx, ty + th]]


def layout(graph, *, direction="LR", column_mode="keys"):
    nodes = sorted(graph["nodes"], key=lambda n: n["id"])
    edges = sorted(graph["edges"], key=lambda e: e["id"])
    ids = [n["id"] for n in nodes]
    sizes = {n["id"]: node_size(n, column_mode) for n in nodes}

    succ = {v: [] for v in ids}
    neighbours = {v: [] for v in ids}
    for e in edges:
        s, t = e["source"], e["target"]
        succ[s].append(t)
        neighbours[s].append(t)
        neighbours[t].append(s)

    layer = _assign_layers(ids, succ)
    components = _weak_components(ids, neighbours)

    positions = {}
    offset = 0
    other = 0
    for members in components:
        comp_pos, cw, ch = _layout_component(members, layer, sizes, neighbours, direction)
        for v, (x, y, w, h, li) in comp_pos.items():
            if direction == "LR":
                y += offset
            else:
                x += offset
            positions[v] = (x, y, w, h, li)
        if direction == "LR":
            offset += ch + COMPONENT_GAP
            other = max(other, cw)
        else:
            offset += cw + COMPONENT_GAP
            other = max(other, ch)
    stacked = max(offset - COMPONENT_GAP, 0)
    if direction == "LR":
        width, height = other, stacked
    else:
        width, height = stacked, other

    routes = {}
    for e in edges:
        s, t = e["source"], e["target"]
        routes[e["id"]] = _route(
            positions[s][:4], positions[t][:4],
            s == t, layer[s] == layer[t], direction,
        )

    return {
        "direction": direction,
        "column_mode": column_mode,
        "positions": {
            v: {"x": x, "y": y, "w": w, "h": h, "layer": li}
            for v, (x, y, w, h, li) in sorted(positions.items())
        },
        "routes": routes,
        "width": width,
        "height": height,
    }
