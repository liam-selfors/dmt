"""Deterministic layered layout and orthogonal edge routes for an ERD graph."""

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


def _strongly_connected(ids, succ):
    """Iterative Tarjan; SCCs are emitted successors-first."""
    index = {}
    low = {}
    on_stack = set()
    stack = []
    result = []
    counter = 0
    for root in ids:
        if root in index:
            continue
        work = [(root, 0)]
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            v, i = work[-1]
            nbrs = succ[v]
            if i < len(nbrs):
                work[-1] = (v, i + 1)
                w = nbrs[i]
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    work.append((w, 0))
                elif w in on_stack:
                    if index[w] < low[v]:
                        low[v] = index[w]
            else:
                work.pop()
                if work:
                    u = work[-1][0]
                    if low[v] < low[u]:
                        low[u] = low[v]
                if low[v] == index[v]:
                    comp = []
                    while True:
                        w = stack.pop()
                        on_stack.discard(w)
                        comp.append(w)
                        if w == v:
                            break
                    result.append(comp)
    return result


def _assign_layers(ids, edges):
    succ = {n: [] for n in ids}
    for e in edges:
        succ[e["source"]].append(e["target"])
    layer = {}
    for comp in _strongly_connected(ids, succ):
        members = set(comp)
        best = -1
        for v in comp:
            for w in succ[v]:
                if w not in members and layer[w] > best:
                    best = layer[w]
        value = best + 1
        for v in comp:
            layer[v] = value
    return layer


def _weak_components(ids, edges):
    parent = {n: n for n in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        a = find(e["source"])
        b = find(e["target"])
        if a != b:
            if a < b:
                parent[b] = a
            else:
                parent[a] = b
    groups = {}
    for n in ids:
        groups.setdefault(find(n), []).append(n)
    comps = [sorted(g) for g in groups.values()]
    comps.sort(key=lambda g: (-len(g), g[0]))
    return comps


def _order_layers(members, layer, neighbours):
    count = max(layer[n] for n in members) + 1
    layers = [[] for _ in range(count)]
    for n in members:
        layers[layer[n]].append(n)

    def reorder(i, ref):
        ref_pos = {n: p for p, n in enumerate(layers[ref])}
        keyed = []
        for idx, n in enumerate(layers[i]):
            positions = [ref_pos[m] for m in neighbours[n] if m in ref_pos]
            bary = sum(positions) / len(positions) if positions else idx
            keyed.append((bary, idx, n))
        keyed.sort(key=lambda t: (t[0], t[1]))
        layers[i] = [t[2] for t in keyed]

    for sweep in range(4):
        if sweep % 2 == 0:
            for i in range(1, count):
                reorder(i, i - 1)
        else:
            for i in range(count - 2, -1, -1):
                reorder(i, i + 1)
    return layers


def _place(layers, sizes, direction):
    pos = {}
    count = len(layers)
    if direction == "LR":
        extents = [
            sum(sizes[n][1] for n in lay) + NODE_GAP * (len(lay) - 1)
            for lay in layers
        ]
        tallest = max(extents)
        for i, lay in enumerate(layers):
            x = i * (NODE_WIDTH + LAYER_GAP)
            y = (tallest - extents[i]) // 2
            for n in lay:
                w, h = sizes[n]
                pos[n] = {"x": x, "y": y, "w": w, "h": h, "layer": i}
                y += h + NODE_GAP
        width = NODE_WIDTH * count + LAYER_GAP * (count - 1)
        height = tallest
    else:
        extents = [
            NODE_WIDTH * len(lay) + NODE_GAP * (len(lay) - 1) for lay in layers
        ]
        widest = max(extents)
        y = 0
        for i, lay in enumerate(layers):
            x = (widest - extents[i]) // 2
            layer_height = max(sizes[n][1] for n in lay)
            for n in lay:
                w, h = sizes[n]
                pos[n] = {"x": x, "y": y, "w": w, "h": h, "layer": i}
                x += w + NODE_GAP
            y += layer_height + LAYER_GAP
        width = widest
        height = y - LAYER_GAP
    return pos, width, height


def _route(s, t, same_node, direction):
    if direction == "LR":
        if same_node:
            x, y, w, h = s["x"], s["y"], s["w"], s["h"]
            cy = y + h // 2
            q = h // 4
            return [[x + w, cy - q], [x + w + 40, cy - q],
                    [x + w + 40, cy + q], [x + w, cy + q]]
        scy = s["y"] + s["h"] // 2
        tcy = t["y"] + t["h"] // 2
        if s["layer"] == t["layer"]:
            m = s["x"] + s["w"] + 20
            return [[s["x"] + s["w"], scy], [m, scy], [m, tcy],
                    [t["x"] + t["w"], tcy]]
        m = (s["x"] + t["x"] + t["w"]) // 2
        return [[s["x"], scy], [m, scy], [m, tcy], [t["x"] + t["w"], tcy]]
    if same_node:
        x, y, w, h = s["x"], s["y"], s["w"], s["h"]
        cx = x + w // 2
        q = w // 4
        return [[cx - q, y + h], [cx - q, y + h + 40],
                [cx + q, y + h + 40], [cx + q, y + h]]
    scx = s["x"] + s["w"] // 2
    tcx = t["x"] + t["w"] // 2
    if s["layer"] == t["layer"]:
        m = s["y"] + s["h"] + 20
        return [[scx, s["y"] + s["h"]], [scx, m], [tcx, m],
                [tcx, t["y"] + t["h"]]]
    m = (s["y"] + t["y"] + t["h"]) // 2
    return [[scx, s["y"]], [scx, m], [tcx, m], [tcx, t["y"] + t["h"]]]


def layout(graph, *, direction="LR", column_mode="keys"):
    nodes = sorted(graph["nodes"], key=lambda n: n["id"])
    edges = sorted(graph["edges"], key=lambda e: e["id"])
    ids = [n["id"] for n in nodes]
    sizes = {n["id"]: node_size(n, column_mode) for n in nodes}

    layer = _assign_layers(ids, edges)

    neighbours = {n: [] for n in ids}
    for e in edges:
        neighbours[e["source"]].append(e["target"])
        neighbours[e["target"]].append(e["source"])

    positions_by_id = {}
    offset = 0
    width = 0
    height = 0
    for ci, members in enumerate(_weak_components(ids, edges)):
        layers = _order_layers(members, layer, neighbours)
        pos, cw, ch = _place(layers, sizes, direction)
        if ci > 0:
            offset += COMPONENT_GAP
        for n, p in pos.items():
            if direction == "LR":
                p["y"] += offset
            else:
                p["x"] += offset
            positions_by_id[n] = p
        if direction == "LR":
            offset += ch
            width = max(width, cw)
            height = offset
        else:
            offset += cw
            height = max(height, ch)
            width = offset

    positions = {n: positions_by_id[n] for n in ids}

    routes = {}
    for e in edges:
        src = e["source"]
        tgt = e["target"]
        routes[e["id"]] = _route(
            positions[src], positions[tgt], src == tgt, direction
        )

    return {
        "direction": direction,
        "column_mode": column_mode,
        "positions": positions,
        "routes": routes,
        "width": width,
        "height": height,
    }
