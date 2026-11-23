# Asset `static/explorer.js`

Kind `javascript`. Helpers: `interface/data/QueryApi.md`. No export
changes its arguments.

```
export function search(graph, text, limit)
export function neighborhood(graph, ids, hops)
export function shortestPath(graph, a, b)
export function applyFilters(graph, f)
export function filtersFrom(pairs)
export function detailHtml(node, graph)
export function resultsHtml(hits, graph)
export function parseHash(hash)
export function formatHash(state)
export function initialState()
export function reduce(state, event, graph)
export function init(document)
```

**State**: `initialState()` is `{"focus": null, "hops": 1, "q": "",
"path": [], "selected": null}`. `reduce(state, event, graph)` returns
`{"state", "effects"}`. Effects: `{"type": "viewer", "event"}` (an
`erd-viewer-render` `reduce` event), `{"type": "detail", "html"}`,
`{"type": "results", "html"}`, `{"type": "searchText", "text"}`,
`{"type": "hash", "value"}` (`formatHash` of `focus`, `hops` only when
`focus` is set, `q` and `path`; `"#"` when that is `""`) and `{"type":
"focusSearch"}`. **Focusing** a node id `n` emits `viewer`
`{type: "highlight", ids: N}`, `viewer` `{type: "fit", ids: N}` and
`detail` `detailHtml(n)`, `N` = `neighborhood(graph, [n], hops)`.
An id that is not a graph node is ignored by every event.

| `event` | New state, then effects in order |
| --- | --- |
| `{"type": "load", "hash"}` | `focus`, `hops` (default 1), `q`, `path` from `parseHash`; `selected` = `focus`. Effects: when `q`, `searchText` and `results`; when `focus`, focusing it; when `path`, `viewer` highlight of `path` |
| `{"type": "search", "text"}` | `q` = `text`; `results` of `search(graph, text)`, `hash` |
| `{"type": "choose", "id"}` | `focus` = `selected` = `id`, `path` `[]`; focusing it, `hash` |
| `{"type": "select", "id", "shift"}` | `shift` with `selected` set and not `id`: `path` = `shortestPath(graph, selected, id)`, effects `viewer` highlight of `path`, `hash`. Otherwise `selected` = `id`, effect `detail` |
| `{"type": "key", "key", "tag"}` | `Escape`: `focus`, `selected` null, `q` `""`, `path` `[]`; `viewer` highlight `[]`, `searchText` `""`, `results` `""`, `hash`. Else nothing when `tag` is `INPUT`, `TEXTAREA` or `SELECT`; `/` → `focusSearch`; `f` → `viewer` `{type: "fit"}`; other keys nothing |
| `{"type": "filters", "filters"}` | `viewer` `{type: "visible", ids}`: `ids` `null` when every list is empty and `changedOnly` is not true, else `applyFilters(graph, filters)` |
| `{"type": "columnMode", "mode"}` | `viewer` `{type: "columnMode", mode}` |

Any other event: the state unchanged and no effects.

**`init(document)`** reads `JSON.parse` of `#dmt-data`'s text and uses
its `graph`; feeds `reduce` with `load` (`location.hash`), `search`
(input on `#dmt-search`), `choose` (a `click` listener attached, after each `results` effect, to
every rendered `.dmt-result`, passing its `data-id`), `select`
(`dmt:select` events' `detail`), `key` (`keydown`: `key` and
`target.tagName`), `filters` (`filtersFrom` of the checked
`#dmt-filters` boxes' `[data-filter, value]`) and `columnMode`
(`#dmt-column-mode`'s value). It applies effects through a table keyed
by effect type: `viewer` dispatches `CustomEvent("dmt:viewer", {detail:
event})` on `document`; `detail`, `results` set the `innerHTML` of
`#dmt-detail`, `#dmt-results`; `searchText` sets `#dmt-search`'s value;
`hash` calls `history.replaceState(null, "", value)`; `focusSearch`
focuses `#dmt-search`. `init` holds no decision of its own.
