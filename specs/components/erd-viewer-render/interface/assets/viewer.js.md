# Asset `static/viewer.js`

Kind `javascript`. `data` is `{"graph": ErdGraph, "layouts": {"keys":
Layout, "all": Layout, "none": Layout}}` (`erd-graph`, `erd-layout`).
Numbers are written with JavaScript's `String(n)`. No export changes
its arguments.

```
export function fitTransform(bounds, viewport, padding)
export function visibleIds(layout, transform, viewport, margin)
export function minimapRect(layout, transform, viewport)
export function crowFoot(x, y, side, cardinality, optional)
export function areaColor(name)
export function changeClass(change)
export function escapeXml(text)
export function nodeSvg(node, pos, columnMode, cls)
export function edgeSvg(edge, route)
export function sceneSvg(data, state)
export function minimapSvg(data, state)
export function exportSvg(data, state)
export function pointerOffset(clientX, clientY, rect)
export function initialState(data, viewport)
export function reduce(state, event, data)
export function init(document)
```

Geometry: `interface/data/Geometry.md`; markup: `interface/data/Markup.md`.

`pointerOffset(clientX, clientY, rect)` is `{"x": clientX − rect.left,
"y": clientY − rect.top}`: a pointer's position relative to a host whose
`getBoundingClientRect()` is `rect`.

**State** is `{"mode", "transform": {"scale", "tx", "ty"}, "viewport":
{"w", "h"}, "highlight": [ids], "visible": [ids] or null, "fitted": bool}`;
`L` below is `data.layouts[state.mode]`. `fitted` is true while the
whole drawing is fitted to the viewport and the user has not panned,
zoomed or focused since, so a change of size or column mode refits it.
`initialState(data, viewport)` is `{"mode": "keys", "transform":
fitTransform({"w": L.width, "h": L.height}, viewport, 40), "viewport",
"highlight": [], "visible": null, "fitted": true}`.

**`reduce(state, event, data)`** returns a new state; an unknown `type`
returns an equal copy. With `s`, `tx`, `ty` the current transform and
`vw`, `vh` the viewport:

| `event` | New state |
| --- | --- |
| `{"type": "resize", "w", "h"}` | `viewport` `{w, h}`; when `fitted`, also `transform` = `fitTransform({w: L.width, h: L.height}, {w, h}, 40)` |
| `{"type": "fit"}` | `transform` = `fitTransform({w: L.width, h: L.height}, viewport, 40)`, `fitted` true |
| `{"type": "fit", "ids"}` | `transform` = `fitTransform` of the bounding box `{x, y, w, h}` of those ids' positions in `L` (ids not in `L` ignored; none left: as `fit` without ids), `fitted` false |
| `{"type": "wheel", "deltaY", "x", "y"}` | `f` = 1.1 when `deltaY < 0`, else 1/1.1; `s2` = `s·f` clamped to [0.05, 4]; `tx2 = x − (x − tx)·s2/s`, `ty2 = y − (y − ty)·s2/s`; `fitted` false |
| `{"type": "drag", "dx", "dy"}` | `tx + dx`, `ty + dy`; `fitted` false |
| `{"type": "center", "id"}` | with `p` its position in `L`: `tx = vw/2 − (p.x + p.w/2)·s`, `ty = vh/2 − (p.y + p.h/2)·s`, `fitted` false; unknown id: unchanged |
| `{"type": "minimap", "x", "y"}` | with `k`, `ox`, `oy` from `minimapRect`: `tx = vw/2 − ((x − ox)/k)·s`, `ty = vh/2 − ((y − oy)/k)·s`; `fitted` false |
| `{"type": "highlight", "ids"}` | `highlight` = the sorted distinct ids |
| `{"type": "visible", "ids"}` | `visible` = the sorted distinct ids, or `null` for `null` |
| `{"type": "columnMode", "mode"}` | `mode` when it is `keys`, `all` or `none`, and when `fitted` also `transform` = `fitTransform` of that mode's layout `{w: width, h: height}` with `viewport` and padding 40; else unchanged |

**`init(document)`** reads `JSON.parse` of `#dmt-data`'s text as `data`,
adds the class `dmt-viewer-host` to `#dmt-erd` and appends to it a
`<div class="dmt-scene">` and a `<div class="dmt-minimap-host">`, renders
the scene and minimap into them, and feeds
`reduce` from: `wheel` (`deltaY`, and the pointer offset
`pointerOffset(ev.clientX, ev.clientY, <scene host>.getBoundingClientRect())`),
registered with the options `{passive: false}` and calling
`preventDefault()` so the page does not scroll, mouse drags, the
host's size, minimap clicks, and `document` `CustomEvent`s named
`dmt:viewer` whose `detail` is an event of the table. After each
render it attaches a `click` listener to every rendered `.dmt-node`,
which dispatches `CustomEvent("dmt:select", {detail: {"id": <its
data-id>, "shift": shiftKey}})` on `document`, so no handler tests
what was clicked; a `dmt:export` event downloads
`exportSvg(data, state)` as `erd.svg`. After each change it schedules
one `requestAnimationFrame` that sets the hosts' `innerHTML` to
`sceneSvg` and `minimapSvg`. `init` holds no decision of its own.
