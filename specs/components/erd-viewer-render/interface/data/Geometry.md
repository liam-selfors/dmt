# Viewer geometry

- `fitTransform(bounds, viewport, padding)`: `bounds` is `{w, h}` or
  `{x, y, w, h}` (`x`, `y` default 0), `padding` defaults to 40. `scale
  = min((vw − 2p)/bw, (vh − 2p)/bh, 2)`; `tx = (vw − bw·scale)/2 −
  bx·scale`, `ty = (vh − bh·scale)/2 − by·scale`. A `bw` or `bh` of 0
  counts as 1.
- `visibleIds(layout, transform, viewport, margin)`: `margin` defaults
  to 100. The sorted ids of `layout.positions` whose screen box
  `(p.x·s + tx, p.y·s + ty, p.w·s, p.h·s)` overlaps the rectangle
  `(−margin, −margin, vw + 2·margin, vh + 2·margin)`: boxes `a`, `b`
  overlap when `a.x < b.x + b.w`, `a.x + a.w > b.x`, `a.y < b.y + b.h`
  and `a.y + a.h > b.y`.
- `minimapRect(layout, transform, viewport)`: the minimap is 160 × 120;
  `k = min(160/W, 120/H)` with `W`, `H` the layout `width` and `height`
  (0 counts as 1). Returns `{k, x: (−tx/s)·k, y: (−ty/s)·k, w:
  (vw/s)·k, h: (vh/s)·k}`.
