# Explorer JavaScript API

Pure helpers on `DMT.query` (graphs are `erd-graph` `ErdGraph` objects;
"neighbours" ignore edge direction):

| Function | Returns |
| --- | --- |
| `search(graph, text, limit = 20)` | up to `limit` results `{id, score, match, column}` for case-insensitive `text` (trimmed; empty → `[]`): score 100 name equals, 80 name starts with, 60 name contains, 40 a column name contains (`match` `column`, `column` set), 20 description contains; best per node; sorted by score descending then name |
| `neighborhood(graph, ids, hops)` | sorted ids within `hops` undirected steps of `ids` (including them) |
| `shortestPath(graph, a, b)` | ids from `a` to `b` along the fewest undirected edges, choosing the smallest id at each tie (breadth-first with sorted neighbours); `[]` when unreachable; `[a]` when `a === b` |
| `applyFilters(graph, f)` | sorted ids of nodes matching every non-empty criterion of `f = {schemas, tags, subjectAreas, packages, changedOnly}` (arrays match any listed value; `changedOnly` keeps nodes with non-null `change`) |
| `detailHtml(node, graph)` | HTML: `<h2>` name, schema/package line, description, a columns `<table>` (name, type, nullable, keys, classification), "References" and "Referenced by" lists of foreign keys with their mode, and dbt models when any; all text escaped |
| `parseHash(hash)` / `formatHash(state)` | `"#focus=a&hops=2&q=x&path=a,b"` ⇄ `{focus: "a", hops: 2, q: "x", path: ["a", "b"]}`, values URI-encoded, keys in that order, absent keys omitted |

`DMT.createExplorer(viewer, graph, elements)` wires a viewer from
`erd-viewer-render` to page elements `{search, results, filters,
detail, columnMode}`: typing searches and lists results; choosing one
focuses it (neighbourhood of `hops`, default 1, others dimmed and the
view fitted to them); clicking a node shows `detailHtml`; shift-click on
a second node highlights `shortestPath`; filter checkboxes call
`setVisible(applyFilters(...))`; keys `/` focuses search, `f` fits,
`Escape` clears focus, path and search; state is mirrored to
`location.hash` with `formatHash` and restored from it on load.
