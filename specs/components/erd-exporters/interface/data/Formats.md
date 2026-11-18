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

**SVG**: `<svg xmlns="http://www.w3.org/2000/svg" width="W" height="H" viewBox="0 0 W H">` where `W` is the layout `width` + 40 and `H` the layout `height` + 40 (a 20-unit margin on every side); every coordinate below is a layout coordinate + 20, written as an integer.
- Per node, in graph order: `<g class="node" data-id="<id>">` holding, when the node has a non-empty description, a `<title>` with the description first, then `<rect x="X" y="Y" width="w" height="h"/>` at the node's position, a header `<text>` with the name, and one `<text>` per shown column.
- Per edge, in graph order: `<path class="edge" data-id="<id>" d="M x0 y0 L x1 y1 L x2 y2 ..."/>` through the edge's route points in order (single spaces, no commas), followed by a crow's-foot marker at the source end (many) and a bar at the target end (one).
