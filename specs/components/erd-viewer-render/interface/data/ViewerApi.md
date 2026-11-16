# Viewer JavaScript API

Pure helpers on `DMT.render`:

| Function | Returns |
| --- | --- |
| `fitTransform(bounds, viewport, padding = 40)` | `{scale, tx, ty}`: `scale = min((vw-2p)/bw, (vh-2p)/bh, 2)`, content centred: `tx = (vw - bw*scale)/2`, `ty = (vh - bh*scale)/2`; bounds/viewport are `{w, h}` |
| `crowFoot(x, y, side, cardinality, optional)` | an SVG path `d` string for the marker at point (x, y) on `side` (`left`, `right`, `top`, `bottom`): `many` draws three lines fanning 12 units outward, `one` a bar 8 units out; `optional` adds a circle-ring hint as an `M`…`A` arc segment |
| `areaColor(name)` | `hsl(<h>, 55%, 92%)` with `h` = (sum of char codes × 37) mod 360; `null` → `#ffffff` |
| `changeClass(change)` | `chg-added`, `chg-changed`, `chg-dropped` or `""` |
| `escapeXml(text)` | `&`, `<`, `>`, `"`, `'` escaped |
| `nodeSvg(node, pos, columnMode)` | a `<g class="dmt-node <changeClass>" data-id="...">` string: rect, header text (name), one row per shown column with a key glyph (`🔑` pk, `🔗` fk) |
| `edgeSvg(edge, route)` | a `<g class="dmt-edge" data-id="...">` string with a `<path>` through the route points and crow's-foot markers (many at the source unless one_to_one, one at the target) |

`DMT.createViewer(container, graph, layout, options)` returns a viewer
with `fit()`, `zoom(factor, cx, cy)`, `panBy(dx, dy)`, `center(id)`,
`highlight(ids)`, `setVisible(ids or null)`, `setLayout(layout)`,
`getTransform()`, `exportSvg()` (a standalone SVG string of the visible
nodes), and `on(event, fn)` for `select` (node id) and `transform`.
Mouse drag pans, wheel zooms about the pointer, clicking a node emits
`select`; a minimap in the bottom-right shows the viewport rectangle and
click-to-pan. CSS classes: `dmt-viewer`, `dmt-node`, `dmt-edge`,
`dmt-minimap`, `chg-added` (green), `chg-changed` (amber), `chg-dropped`
(red, dashed), `dmt-dim` (opacity 0.15), `dmt-highlight`.
