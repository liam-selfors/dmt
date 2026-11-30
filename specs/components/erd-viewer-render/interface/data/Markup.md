# Viewer markup

Every text and attribute value passes through `escapeXml` (`&`, `<`,
`>`, `"`, `'` → `&amp;`, `&lt;`, `&gt;`, `&quot;`, `&#39;`).

- `areaColor(name)`: `hsl(<h>, 55%, 92%)` with `h` = (sum of the char
  codes of `name`) × 37 mod 360; `null` → `#ffffff`.
- `changeClass(change)`: `chg-added`, `chg-changed`, `chg-dropped`, or
  `""` for anything else.
- `crowFoot(x, y, side, cardinality, optional)`: `(ux, uy)` is `(1, 0)`
  for `right`, `(−1, 0)` `left`, `(0, 1)` `bottom`, `(0, −1)` `top`.
  `many`: tip `T = (x + 12ux, y + 12uy)`, `M Tx Ty L x−6uy y−6ux M Tx
  Ty L x y M Tx Ty L x+6uy y+6ux`. `one`: `m = (x + 8ux, y + 8uy)`, `M
  mx−6uy my−6ux L mx+6uy my+6ux`. `optional` appends ` M cx+4 cy A 4 4
  0 1 0 cx−4 cy A 4 4 0 1 0 cx+4 cy` with `c = (x + 20ux, y + 20uy)`.
- `nodeSvg(node, pos, columnMode, cls)`: `<g class="dmt-node[
  <changeClass>][ <cls>]" data-id="<id>" transform="translate(<x>
  <y>)"><rect width="<w>" height="<h>" fill="<areaColor(subject_area)>"/><text
  class="dmt-title" x="8" y="20"><name></text>`, then for the i-th
  shown column (`all`: every column; `keys`: pk, fk or unique; `none`:
  none) `<text class="dmt-col" x="8" y="<42 + 18i>"><glyph><name>
  <type></text>` (glyph `🔑 ` for pk, else `🔗 ` for fk, else none),
  then `</g>`. Empty class parts and their space are omitted.
- `edgeSvg(edge, route)`: `<g class="dmt-edge[ <changeClass>]"
  data-id="<id>"><path d="M x0 y0 L x1 y1 …"/><path class="dmt-marker"
  d="<source marker>"/><path class="dmt-marker" d="<target
  marker>"/></g>`. The source marker is `crowFoot` at `P0`, side toward
  `P1`, `one` for `one_to_one` else `many`, not optional; the target
  marker is at `Pn`, side toward `Pn−1`, `one`, optional when
  `edge.optional`. The side toward `Q` from `P` is `right` when `Q.x >
  P.x`, `left` when `Q.x < P.x`, else `bottom` when `Q.y > P.y`, else
  `top`.
- `sceneSvg(data, state)`: `<svg class="dmt-viewer" width="vw"
  height="vh"><g transform="translate(tx ty) scale(s)">`, the edges
  (graph order) whose both ends are drawn, the drawn nodes (graph
  order), `</g></svg>`. A node is drawn when it is in `visibleIds(L,
  transform, viewport)` and `visible` is `null` or holds it; with a
  non-empty `highlight` its `cls` is `dmt-highlight` when highlighted,
  else `dmt-dim`.
- `minimapSvg(data, state)`: `<svg class="dmt-minimap" width="160"
  height="120">`, per node of `L` in graph order `<rect x="p.x·k + ox"
  y="p.y·k + oy" width="p.w·k" height="p.h·k"/>` (`k`, `ox`, `oy` from
  `minimapRect`), then `<rect
  class="dmt-minimap-view" x y width height/>` from `minimapRect`,
  `</svg>`.
- `exportSvg(data, state)`: `<svg xmlns="http://www.w3.org/2000/svg"
  width="W+40" height="H+40" viewBox="0 0 W+40 H+40"><style>.dmt-node
  rect{stroke:#334e68}.dmt-edge path{fill:none;stroke:#627d98}text{font:12px
  sans-serif}</style><g transform="translate(20 20)">`, the edges and
  nodes drawn when `visible` is `null` or holds them (no culling, no
  `cls`), `</g></svg>`.
