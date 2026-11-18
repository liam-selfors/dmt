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

Routes, with `cx = x + w // 2` and `cy = y + h // 2` of a node:

| Case | Points |
| --- | --- |
| LR, target in an earlier layer | `[[s.x, s.cy], [m, s.cy], [m, t.cy], [t.x + t.w, t.cy]]`, `m = (s.x + t.x + t.w) // 2` |
| LR, same layer (a cycle) | `[[s.x + s.w, s.cy], [m, s.cy], [m, t.cy], [t.x + t.w, t.cy]]`, `m = s.x + s.w + 20` |
| TB, target in an earlier layer | `[[s.cx, s.y], [s.cx, m], [t.cx, m], [t.cx, t.y + t.h]]`, `m = (s.y + t.y + t.h) // 2` |
| TB, same layer | `[[s.cx, s.y + s.h], [s.cx, m], [t.cx, m], [t.cx, t.y + t.h]]`, `m = s.y + s.h + 20` |
| LR self-edge | `[[x + w, cy - h // 4], [x + w + 40, cy - h // 4], [x + w + 40, cy + h // 4], [x + w, cy + h // 4]]` |
| TB self-edge | `[[cx - w // 4, y + h], [cx - w // 4, y + h + 40], [cx + w // 4, y + h + 40], [cx + w // 4, y + h]]` |

Barycentre ordering: a node's barycentre against the reference layer is
the mean position (0-based index) in that layer of its neighbours there,
counting a neighbour once per edge in either direction; a node with no
neighbour there keeps its current index as barycentre; nodes are sorted
by (barycentre, current index). Sweep 0 and 2 go forward (layer `i`
against `i - 1`, for `i = 1 … L-1`), sweeps 1 and 3 backward (layer `i`
against `i + 1`, for `i = L-2 … 0`).
