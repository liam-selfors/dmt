"""ERD layout: deterministic layered layout and orthogonal edge routes."""

from fractions import Fraction

NODE_WIDTH = 240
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
    return (NODE_WIDTH, 36 + 18 * k)


def _assign_layers(ids, succ):
    index = {}
    low = {}
    on_stack = set()
    stack = []
    layer = {}
    counter = 0
    for root in ids:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        work = [(root, 0)]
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
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    u = work[-1][0]
                    low[u] = min(low[u], low[v])
                if low[v] == index[v]:
                    members = []
                    while True:
                        w = stack.pop()
                        on_stack.discard(w)
                        members.append(w)
                        if w == v:
                            break
                    mset = set(members)
                    lv = 0
                    for m in members:
                        for w in succ[m]:
                            if w not in mset:
                                lv = max(lv, layer[w] + 1)
                    for m in members:
                        layer[m] = lv
    return layer


def _weak_components(ids, nbr):
    seen = set()
    comps = []
    for root in ids:
        if root in seen:
            continue
        seen.add(root)
        members = [root]
        queue = [root]
        while queue:
            v = queue.pop()
            for w in nbr[v]:
                if w not in seen:
                    seen.add(w)
                    members.append(w)
                    queue.append(w)
        members.sort()
        comps.append(members)
    comps.sort(key=lambda c: (-len(c), c[0]))
    return comps


def _order_layers(members, layer, nbr):
    count = max(layer[v] for v in members) + 1
    layers = [[] for _ in range(count)]
    for v in members:
        layers[layer[v]].append(v)
    idx = {}
    for lst in layers:
        for j, v in enumerate(lst):
            idx[v] = j
    for sweep in range(4):
        if sweep % 2 == 0:
            seq = [(i, i - 1) for i in range(1, count)]
        else:
            seq = [(i, i + 1) for i in range(count - 2, -1, -1)]
        for i, ref in seq:
            keys = {}
            for v in layers[i]:
                ps = [idx[w] for w in nbr[v] if layer[w] == ref]
                bary = Fraction(sum(ps), len(ps)) if ps else Fraction(idx[v])
                keys[v] = (bary, idx[v])
            layers[i].sort(key=keys.__getitem__)
            for j, v in enumerate(layers[i]):
                idx[v] = j
    return layers


def _place(layers, sizes, direction):
    positions = {}
    count = len(layers)
    if direction == "LR":
        extents = [
            sum(sizes[v][1] for v in lst) + NODE_GAP * (len(lst) - 1)
            for lst in layers
        ]
        tallest = max(extents)
        for i, lst in enumerate(layers):
            x = i * (NODE_WIDTH + LAYER_GAP)
            y = (tallest - extents[i]) // 2
            for v in lst:
                w, h = sizes[v]
                positions[v] = {"x": x, "y": y, "w": w, "h": h, "layer": i}
                y += h + NODE_GAP
        width = NODE_WIDTH * count + LAYER_GAP * (count - 1)
        return positions, width, tallest
    extents = [
        NODE_WIDTH * len(lst) + NODE_GAP * (len(lst) - 1) for lst in layers
    ]
    widest = max(extents)
    y = 0
    for i, lst in enumerate(layers):
        x = (widest - extents[i]) // 2
        layer_h = max(sizes[v][1] for v in lst)
        for v in lst:
            w, h = sizes[v]
            positions[v] = {"x": x, "y": y, "w": w, "h": h, "layer": i}
            x += w + NODE_GAP
        y += layer_h + LAYER_GAP
    height = y - LAYER_GAP
    return positions, widest, height


def _route(s, t, self_edge, direction):
    if self_edge:
        x, y, w, h = s["x"], s["y"], s["w"], s["h"]
        cx = x + w // 2
        cy = y + h // 2
        if direction == "LR":
            return [[x + w, cy - h // 4], [x + w + 40, cy - h // 4],
                    [x + w + 40, cy + h // 4], [x + w, cy + h // 4]]
        return [[cx - w // 4, y + h], [cx - w // 4, y + h + 40],
                [cx + w // 4, y + h + 40], [cx + w // 4, y + h]]
    scx = s["x"] + s["w"] // 2
    scy = s["y"] + s["h"] // 2
    tcx = t["x"] + t["w"] // 2
    tcy = t["y"] + t["h"] // 2
    same = s["layer"] == t["layer"]
    if direction == "LR":
        if same:
            m = s["x"] + s["w"] + 20
            return [[s["x"] + s["w"], scy], [m, scy], [m, tcy],
                    [t["x"] + t["w"], tcy]]
        m = (s["x"] + t["x"] + t["w"]) // 2
        return [[s["x"], scy], [m, scy], [m, tcy], [t["x"] + t["w"], tcy]]
    if same:
        m = s["y"] + s["h"] + 20
        return [[scx, s["y"] + s["h"]], [scx, m], [tcx, m],
                [tcx, t["y"] + t["h"]]]
    m = (s["y"] + t["y"] + t["h"]) // 2
    return [[scx, s["y"]], [scx, m], [tcx, m], [tcx, t["y"] + t["h"]]]


def layout(graph, *, direction="LR", column_mode="keys"):
    nodes = sorted(graph["nodes"], key=lambda n: n["id"])
    edges = graph["edges"]
    ids = [n["id"] for n in nodes]
    sizes = {n["id"]: node_size(n, column_mode) for n in nodes}

    succ = {v: [] for v in ids}
    nbr = {v: [] for v in ids}
    for e in edges:
        s, t = e["source"], e["target"]
        if s != t:
            succ[s].append(t)
            nbr[s].append(t)
            nbr[t].append(s)

    layer = _assign_layers(ids, succ)
    comps = _weak_components(ids, nbr)

    positions_all = {}
    offset = 0
    total_w = 0
    total_h = 0
    for ci, members in enumerate(comps):
        layers = _order_layers(members, layer, nbr)
        positions, cw, ch = _place(layers, sizes, direction)
        gap = COMPONENT_GAP if ci > 0 else 0
        if direction == "LR":
            offset += gap
            for p in positions.values():
                p["y"] += offset
            offset += ch
            total_w = max(total_w, cw)
            total_h = offset
        else:
            offset += gap
            for p in positions.values():
                p["x"] += offset
            offset += cw
            total_w = offset
            total_h = max(total_h, ch)
        positions_all.update(positions)

    ordered_positions = {v: positions_all[v] for v in ids}
    routes = {}
    for e in edges:
        s, t = e["source"], e["target"]
        routes[e["id"]] = _route(
            positions_all[s], positions_all[t], s == t, direction
        )

    return {
        "direction": direction,
        "column_mode": column_mode,
        "positions": ordered_positions,
        "routes": routes,
        "width": total_w,
        "height": total_h,
    }
