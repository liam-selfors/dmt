"""Deterministic layered layout for ERD graphs."""

from bisect import bisect_left
from fractions import Fraction

NODE_W = 240
LAYER_GAP = 120
NODE_GAP = 40
COMP_GAP = 80


def node_size(node, column_mode):
    cols = node["columns"]
    if column_mode == "all":
        k = len(cols)
    elif column_mode == "keys":
        k = sum(1 for c in cols if c["pk"] or c["fk"] or c["unique"])
    else:
        k = 0
    return (NODE_W, 36 + 18 * k)


def _scc_layers(ids, out):
    index = {}
    low = {}
    stack = []
    onstack = set()
    comp_of = {}
    comp_layer = {}
    counter = 0
    ncomp = 0
    for root in ids:
        if root in index:
            continue
        index[root] = low[root] = counter
        counter += 1
        stack.append(root)
        onstack.add(root)
        work = [(root, iter(out[root]))]
        while work:
            node, it = work[-1]
            advanced = False
            for w in it:
                if w not in index:
                    index[w] = low[w] = counter
                    counter += 1
                    stack.append(w)
                    onstack.add(w)
                    work.append((w, iter(out[w])))
                    advanced = True
                    break
                if w in onstack:
                    low[node] = min(low[node], index[w])
            if advanced:
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                members = []
                while True:
                    m = stack.pop()
                    onstack.discard(m)
                    members.append(m)
                    if m == node:
                        break
                cid = ncomp
                ncomp += 1
                for m in members:
                    comp_of[m] = cid
                best = -1
                for m in members:
                    for t in out[m]:
                        tc = comp_of[t]
                        if tc != cid and comp_layer[tc] > best:
                            best = comp_layer[tc]
                comp_layer[cid] = best + 1
    return {v: comp_layer[comp_of[v]] for v in ids}


def _weak_components(ids, edges):
    parent = {v: v for v in ids}

    def find(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    for e in edges:
        a = find(e["source"])
        b = find(e["target"])
        if a != b:
            parent[a] = b
    groups = {}
    for v in ids:
        groups.setdefault(find(v), []).append(v)
    comps = list(groups.values())
    comps.sort(key=lambda g: (-len(g), min(g)))
    return comps


def _channel(s_c, t_c, spans):
    cands = {s_c, t_c}
    for lo, hi in spans:
        cands.add(lo - 20)
        cands.add(hi + 20)
    merged = []
    for lo, hi in sorted(spans):
        if merged and lo < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    starts = [m[0] for m in merged]
    for c in sorted(cands, key=lambda c: (abs(c - s_c) + abs(c - t_c), c)):
        if c < 0:
            continue
        i = bisect_left(starts, c) - 1
        if i >= 0 and c < merged[i][1]:
            continue
        return c


def _dedup(points):
    result = []
    for p in points:
        if not result or result[-1] != p:
            result.append(p)
    return result


def layout(graph, *, direction="LR", column_mode="keys"):
    nodes = graph["nodes"]
    edges = graph["edges"]
    ids = sorted(n["id"] for n in nodes)
    size = {n["id"]: node_size(n, column_mode) for n in nodes}
    out = {v: [] for v in ids}
    nbrs = {v: [] for v in ids}
    for e in edges:
        s, t = e["source"], e["target"]
        out[s].append(t)
        nbrs[s].append(t)
        nbrs[t].append(s)

    layer_of = _scc_layers(ids, out)
    comps = _weak_components(ids, edges)

    positions = {}
    comp_index = {}
    local = {}
    comp_layers = []
    offset = 0
    for ci, comp in enumerate(comps):
        L = max(layer_of[v] for v in comp) + 1
        layers = [[] for _ in range(L)]
        for v in sorted(comp):
            layers[layer_of[v]].append(v)
            comp_index[v] = ci

        for sweep in range(4):
            if sweep % 2 == 0:
                order = [(i, i - 1) for i in range(1, L)]
            else:
                order = [(i, i + 1) for i in range(L - 2, -1, -1)]
            for i, ref in order:
                pos_ref = {v: j for j, v in enumerate(layers[ref])}
                keyed = []
                for j, v in enumerate(layers[i]):
                    ps = [pos_ref[u] for u in nbrs[v] if u in pos_ref]
                    bc = Fraction(sum(ps), len(ps)) if ps else Fraction(j)
                    keyed.append((bc, j, v))
                keyed.sort()
                layers[i] = [v for _, _, v in keyed]

        if direction == "LR":
            extents = [sum(size[v][1] for v in lay) + NODE_GAP * (len(lay) - 1)
                       for lay in layers]
            tallest = max(extents)
            for i, lay in enumerate(layers):
                y = (tallest - extents[i]) // 2
                x = i * (NODE_W + LAYER_GAP)
                for v in lay:
                    w, h = size[v]
                    local[v] = (x, y, w, h)
                    y += h + NODE_GAP
            cw = NODE_W * L + LAYER_GAP * (L - 1)
            ch = tallest
        else:
            extents = [NODE_W * len(lay) + NODE_GAP * (len(lay) - 1)
                       for lay in layers]
            widest = max(extents)
            y = 0
            for i, lay in enumerate(layers):
                x = (widest - extents[i]) // 2
                lh = max(size[v][1] for v in lay)
                for v in lay:
                    w, h = size[v]
                    local[v] = (x, y, w, h)
                    x += w + NODE_GAP
                y += lh + LAYER_GAP
            cw = widest
            ch = y - LAYER_GAP
        comp_layers.append((layers, offset))
        if direction == "LR":
            offset += ch + COMP_GAP
        else:
            offset += cw + COMP_GAP

    def shift(ci, x, y):
        off = comp_layers[ci][1]
        if direction == "LR":
            return [x, y + off]
        return [x + off, y]

    for v in ids:
        x, y, w, h = local[v]
        sx, sy = shift(comp_index[v], x, y)
        positions[v] = {"x": sx, "y": sy, "w": w, "h": h, "layer": layer_of[v]}

    def far(layer):
        return max(local[v][1] + local[v][3] for v in layer)

    routes = {}
    for e in edges:
        s, t = e["source"], e["target"]
        ci = comp_index[s]
        layers = comp_layers[ci][0]
        sx, sy, sw, sh = local[s]
        tx, ty, tw, th = local[t]
        scx, scy = sx + sw // 2, sy + sh // 2
        tcx, tcy = tx + tw // 2, ty + th // 2
        ls, lt = layer_of[s], layer_of[t]
        if s == t:
            if direction == "LR":
                pts = [[sx + sw, scy - sh // 4], [sx + sw + 40, scy - sh // 4],
                       [sx + sw + 40, scy + sh // 4], [sx + sw, scy + sh // 4]]
            else:
                pts = [[scx - sw // 4, sy + sh], [scx - sw // 4, sy + sh + 40],
                       [scx + sw // 4, sy + sh + 40], [scx + sw // 4, sy + sh]]
        elif ls == lt:
            if direction == "LR":
                m = sx + sw + 20
                pts = [[sx + sw, scy], [m, scy], [m, tcy], [tx + tw, tcy]]
            else:
                m = far(layers[ls]) + 20
                pts = [[scx, sy + sh], [scx, m], [tcx, m], [tcx, ty + th]]
        elif ls - lt == 1:
            if direction == "LR":
                m = sx - 60
                pts = [[sx, scy], [m, scy], [m, tcy], [tx + tw, tcy]]
            else:
                m = sy - 60
                pts = [[scx, sy], [scx, m], [tcx, m], [tcx, ty + th]]
        else:
            between = [v for li in range(lt + 1, ls) for v in layers[li]]
            if direction == "LR":
                spans = [(local[v][1], local[v][1] + local[v][3]) for v in between]
                c = _channel(scy, tcy, spans)
                m = sx - 60
                k = tx + tw + 60
                pts = [[sx, scy], [m, scy], [m, c], [k, c], [k, tcy], [tx + tw, tcy]]
            else:
                spans = [(local[v][0], local[v][0] + local[v][2]) for v in between]
                c = _channel(scx, tcx, spans)
                m = sy - 60
                k = far(layers[lt]) + 60
                pts = [[scx, sy], [scx, m], [c, m], [c, k], [tcx, k], [tcx, ty + th]]
        routes[e["id"]] = [shift(ci, p[0], p[1]) for p in _dedup(pts)]

    width = 0
    height = 0
    for p in positions.values():
        width = max(width, p["x"] + p["w"])
        height = max(height, p["y"] + p["h"])
    for pts in routes.values():
        for x, y in pts:
            width = max(width, x)
            height = max(height, y)

    return {"direction": direction, "column_mode": column_mode,
            "positions": positions, "routes": routes,
            "width": width, "height": height}
