# `Layout`

```json
{"direction": "LR", "column_mode": "keys",
 "positions": {"entity.shop.orders": {"x": 0, "y": 0, "w": 240, "h": 64, "layer": 0}},
 "routes": {"entity.shop.orders|fk_orders_customer": [[240, 32], [300, 32], [300, 120], [360, 120]]},
 "width": 600, "height": 400}
```

Geometry constants: node width 240; header 28; 18 per shown column;
bottom padding 8 (so `h = 36 + 18 * shown columns`); gap between layers
120; gap between nodes in a layer 40; gap between components 80. All
coordinates are integers, the top-left of the bounding box at (0, 0).

Placement (`//` is integer division). LR: a layer's extent is width 240
and height `sum(h) + 40 * (n - 1)`; `tallest` is the largest extent
height in the component; the layer's first node is at
`y = (tallest - extent height) // 2`, later nodes 40 below the previous
one; layer `i` is at `x = i * (240 + 120)`. The component is
`240 * L + 120 * (L - 1)` wide and `tallest` high. TB swaps the roles:
extent width `240 * n + 40 * (n - 1)`, first node at
`x = (widest - extent width) // 2`, layer `i` at `y` = sum of the
previous layers' heights (each the tallest node of that layer) plus 120
per previous layer.

Routes, with `cx = x + w // 2` and `cy = y + h // 2` of a node, and `far`
of a layer the largest `y + h` of its nodes (all in the coordinates of
the component, before it is stacked):

| Case | Points |
| --- | --- |
| LR, target in the layer before | `[[s.x, s.cy], [m, s.cy], [m, t.cy], [t.x + t.w, t.cy]]`, `m = s.x - 60` |
| LR, target two or more layers back | `[[s.x, s.cy], [m, s.cy], [m, c], [k, c], [k, t.cy], [t.x + t.w, t.cy]]`, `m = s.x - 60`, `k = t.x + t.w + 60`, `c` the channel below |
| LR, same layer (a cycle) | `[[s.x + s.w, s.cy], [m, s.cy], [m, t.cy], [t.x + t.w, t.cy]]`, `m = s.x + s.w + 20` |
| TB, target in the layer before | `[[s.cx, s.y], [s.cx, m], [t.cx, m], [t.cx, t.y + t.h]]`, `m = s.y - 60` |
| TB, target two or more layers back | `[[s.cx, s.y], [s.cx, m], [c, m], [c, k], [t.cx, k], [t.cx, t.y + t.h]]`, `m = s.y - 60`, `k = far + 60` of the target's layer, `c` the channel below |
| TB, same layer | `[[s.cx, s.y + s.h], [s.cx, m], [t.cx, m], [t.cx, t.y + t.h]]`, `m = far + 20` of the layer |
| LR self-edge | `[[x + w, cy - h // 4], [x + w + 40, cy - h // 4], [x + w + 40, cy + h // 4], [x + w, cy + h // 4]]` |
| TB self-edge | `[[cx - w // 4, y + h], [cx - w // 4, y + h + 40], [cx + w // 4, y + h + 40], [cx + w // 4, y + h]]` |

The channel `c` is the line on which a route passes the layers between
its source and its target. In LR it is a y: the candidates are `s.cy`,
`t.cy`, and `y - 20` and `y + h + 20` of every node in the layers
between. A candidate is free when it is not negative and no node of
those layers has `y < candidate < y + h`; `c` is the free candidate with
the smallest `abs(c - s.cy) + abs(c - t.cy)`, the smallest one on a tie.
In TB it is an x, with `cx`, `x` and `w` in place of `cy`, `y` and `h`.
A point equal to the one before it is left out of a route, so a channel
at `s.cy` or `t.cy` gives five points and a straight line fewer.

Barycentre ordering: a node's barycentre against the reference layer is
the mean position (0-based index) in that layer of its neighbours there,
counting a neighbour once per edge in either direction; a node with no
neighbour there keeps its current index as barycentre; nodes are sorted
by (barycentre, current index). Sweep 0 and 2 go forward (layer `i`
against `i - 1`, for `i = 1 … L-1`), sweeps 1 and 3 backward (layer `i`
against `i + 1`, for `i = L-2 … 0`).
