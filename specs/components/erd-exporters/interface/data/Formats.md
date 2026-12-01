# Formats

Entity labels: `<name>` (`<schema>.<name>` in DBML). Column type text
in Mermaid replaces each run of non-alphanumeric characters by `_` and
strips trailing `_` (`decimal(10,2)` → `decimal_10_2`).

**Mermaid**: `erDiagram`, then per node `  <name> {` / `    <type> <col>[ PK][ FK][ UK]` / `  }`,
then per edge `  <target name> <left>--<right> <source name> : "<fk name>"`
with `<left>` at the target (parent) end and `<right>` at the source
(child) end. The foreign key's optionality says how many parents a child
has, so `<left>` is `|o` when the edge is `optional` and `||` otherwise.
A foreign key never requires a parent to have children, so `<right>` is
`o{` for many_to_one and `o|` for one_to_one, whatever the optionality.
For example, a mandatory many_to_one is `customer ||--o{ orders`, an
optional many_to_one `customer |o--o{ orders` and an optional one_to_one
`customer |o--o| orders`.

**DBML**: per node `Table <schema>.<name> {` / `  <col> "<type>" [pk, not null, unique, note: '<desc>']` (only applicable settings, omitted brackets when none) / `  Note: '<desc>'` (when described) / `}` with a blank line between tables;
then per edge `Ref <fk name>: <schema>.<source>.<col> > <schema>.<target>.<col>` (composite keys write the columns as `(c1, c2)` in place of `<col>` on both sides, e.g. `Ref fk_x: core.a.(k1, k2) > core.b.(k1, k2)`).

**PlantUML**: `@startuml`, `hide circle`, per node `entity "<name>" as <id-safe name> {` / key columns as `  * <col> : <type> <<PK>>` / `  --` / other columns (`  * ` when not nullable, `    ` otherwise) `<col> : <type>[ <<FK>>]` / `}`, per edge `<target> <left>..<right> <source>` with `<left>` and `<right>` as in Mermaid, `@enduml`.

**DOT**: `digraph erd {`, `rankdir=LR; node [shape=plaintext];`, per node an HTML-table label `<<table border="0" cellborder="1" cellspacing="0">` + a header row `<tr><td><b><name></b></td></tr>` + (when described) `<tr><td><i><description></i></td></tr>` + one `<tr><td><col> <type></td></tr>` per shown column + `</table>>`, per edge `"<source id>" -> "<target id>" [label="<fk name>"];`, `}`.

**SVG**: lines joined by `\n` with a trailing `\n`; every coordinate is a layout coordinate + 20 (a 20-unit margin on every side), written as an integer.
- Line 1: `<svg xmlns="http://www.w3.org/2000/svg" width="W" height="H" viewBox="0 0 W H">` with `W` = layout `width` + 40 and `H` = layout `height` + 40.
- Line 2: `<style>rect{fill:#fff;stroke:#333}text{font:12px sans-serif}.edge,.crowsfoot,.bar{fill:none;stroke:#555}</style>`.
- Per node, in graph order, with `X`, `Y` its position + 20: `<g class="node" data-id="<id>">`; when described, `<title><description></title>`; `<rect x="X" y="Y" width="w" height="h"/>`; `<text x="X+8" y="Y+20"><name></text>`; for the i-th shown column (from 0) `<text x="X+8" y="Y+42+18i"><col> <type></text>`; `</g>`.
- Per edge, in graph order, with route points `P0 … Pn` (each + 20): `<path class="edge" data-id="<id>" d="M x0 y0 L x1 y1 …"/>` (single spaces, no commas); then the crow's foot at the source end, with `(dx, dy)` the sign (−1, 0, 1) of each component of `P1 − P0` and tip `T = P0 + 12·(dx, dy)`: `<path class="crowsfoot" d="M Tx Ty L x0−6dy y0−6dx M Tx Ty L x0 y0 M Tx Ty L x0+6dy y0+6dx"/>`; then the bar at the target end, with `(bx, by)` the sign of each component of `Pn−1 − Pn` and `M = Pn + 8·(bx, by)`: `<path class="bar" d="M Mx−6by My−6bx L Mx+6by My+6bx"/>`.
- Last line: `</svg>`.
