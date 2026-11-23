# Explorer query helpers

Graphs are `erd-graph` `ErdGraph` values; "neighbours" ignore edge
direction. Every text written into HTML is escaped (`&`, `<`, `>`, `"`,
`'` → `&amp;`, `&lt;`, `&gt;`, `&quot;`, `&#39;`).

| Export | Returns |
| --- | --- |
| `search(graph, text, limit)` | up to `limit` (default 20) results `{id, score, match, column}` for case-insensitive `text` (trimmed; empty → `[]`): score 100 name equals, 80 name starts with, 60 name contains (`match` `name`, `column` null), 40 a column name contains (`match` `column`, `column` its first such column), 20 description contains (`match` `description`); best per node; sorted by score descending then name |
| `neighborhood(graph, ids, hops)` | sorted ids within `hops` undirected steps of `ids` (including them) |
| `shortestPath(graph, a, b)` | ids from `a` to `b` along the fewest undirected edges, breadth-first visiting neighbours in sorted order; `[]` when unreachable; `[a]` when `a === b` |
| `applyFilters(graph, f)` | sorted ids of nodes matching every non-empty criterion of `f = {schemas, tags, subjectAreas, packages, changedOnly}` (missing keys are empty; arrays match any listed value; `changedOnly` true keeps nodes with non-null `change`) |
| `filtersFrom(pairs)` | from `[key, value]` pairs of checked boxes: `{schemas, tags, subjectAreas, packages}` lists of the values in pair order and `changedOnly` true when a `changedOnly` pair is present; other keys ignored |
| `resultsHtml(hits, graph)` | per hit `<li class="dmt-result" data-id="<id>"><name></li>`, with ` <small><column></small>` before `</li>` when `column` is set; joined with no separator |
| `parseHash(hash)` / `formatHash(state)` | `"#focus=a&hops=2&q=x&path=a,b"` ⇄ `{focus: "a", hops: 2, q: "x", path: ["a", "b"]}`; values URI-component-encoded (each path id separately, joined by `,`); keys in that order; a key that is absent, `null`, `""` or `[]` is omitted; nothing to write → `""` |

`detailHtml(node, graph)`: `<h2><name></h2><p class="dmt-sub"><schema> ·
<package></p>`, then `<p><description></p>` when non-empty, then `<table
class="dmt-cols"><tr><th>column</th><th>type</th><th>nullable</th><th>keys</th><th>classification</th></tr>`
and per column `<tr><td><name></td><td><type></td><td>yes|no</td><td><keys></td><td><classification
or ""></td></tr>` (`keys` the applying `PK`, `FK`, `UK` joined by a
space), `</table>`; then, when any, `<h3>References</h3><ul>` with
`<li><fk name> → <target name> (<mode or ->)</li>` per edge whose source
is the node, `</ul>`; `<h3>Referenced by</h3><ul>` with `<li><fk name> ←
<source name> (<mode or ->)</li>` per edge whose target is the node,
`</ul>`; and `<h3>dbt</h3><ul>` with `<li><model></li>` per entry of
`node.dbt.models`, `</ul>`. Edges are in graph order.
