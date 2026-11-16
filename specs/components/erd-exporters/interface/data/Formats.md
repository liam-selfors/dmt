# Formats

Entity labels: `<name>` (`<schema>.<name>` in DBML). Column type text
in Mermaid replaces each run of non-alphanumeric characters by `_` and
strips trailing `_` (`decimal(10,2)` → `decimal_10_2`).

**Mermaid**: `erDiagram`, then per node `  <name> {` / `    <type> <col>[ PK][ FK][ UK]` / `  }`,
then per edge `  <target name> <left>--<right> <source name> : "<fk name>"`
with `<left>` `||` and `<right>` `o{` (many_to_one, optional), `|{`
(many_to_one, mandatory), `o|` (one_to_one, optional), `||` (one_to_one,
mandatory).

**DBML**: per node `Table <schema>.<name> {` / `  <col> "<type>" [pk, not null, unique, note: '<desc>']` (only applicable settings, omitted brackets when none) / `  Note: '<desc>'` (when described) / `}` with a blank line between tables;
then per edge `Ref <fk name>: <schema>.<source>.<col> > <schema>.<target>.<col>` (`.(c1, c2)` for composite keys).

**PlantUML**: `@startuml`, `hide circle`, per node `entity "<name>" as <id-safe name> {` / key columns as `  * <col> : <type> <<PK>>` / `  --` / other columns (`  * ` when not nullable, `    ` otherwise) `<col> : <type>[ <<FK>>]` / `}`, per edge `<target> ||..<o{ | |{ | o| | ||> <source>`, `@enduml`.

**DOT**: `digraph erd {`, `rankdir=LR; node [shape=plaintext];`, per node an HTML-table label (header row with the name, one row per column), per edge `"<source id>" -> "<target id>" [label="<fk name>"];`, `}`.

**SVG**: `<svg xmlns="http://www.w3.org/2000/svg" width=... height=... viewBox="0 0 W H">` from `erd-layout` `layout(graph, column_mode=...)` plus a 20-unit margin; per node a `<g class="node" data-id="...">` with a `<rect>`, a header `<text>`, and one `<text>` per shown column; per edge a `<path class="edge" data-id="...">` along its route with a crow's-foot marker at the source end (many) and a bar at the target end (one).
