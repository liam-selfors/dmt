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
- `minimapRect(layout, transform, viewport)`: the minimap is 160 × 120
  and shows the union of the drawing and the view, centred, so the view
  rectangle always lies inside it. With `W`, `H` the layout `width` and
  `height` (0 counts as 1) and the view in layout units `vx = −tx/s`,
  `vy = −ty/s`, `uw = vw/s`, `uh = vh/s`: `x0 = min(0, vx)`, `y0 =
  min(0, vy)`, `bw = max(W, vx + uw) − x0`, `bh = max(H, vy + uh) − y0`
  (0 counts as 1); `k = min(160/bw, 120/bh)`; `ox = (160 − bw·k)/2 −
  x0·k`, `oy = (120 − bh·k)/2 − y0·k`. Returns `{k, ox, oy, x: vx·k +
  ox, y: vy·k + oy, w: uw·k, h: uh·k}`.
