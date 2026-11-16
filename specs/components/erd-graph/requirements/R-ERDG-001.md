# R-ERDG-001

**R-ERDG-001** — `build_graph` MUST produce one node per `entity` and `source` node of the manifest and one edge per foreign key whose target is in the manifest, shaped as `interface/data/ErdGraph.md`, with `pk` true for primary key columns, `unique` true for columns that alone form a unique key, `fk` true for columns in any foreign key, and `subject_areas`, `schemas`, `packages` the sorted distinct non-null values.
