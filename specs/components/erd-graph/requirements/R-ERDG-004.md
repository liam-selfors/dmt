# R-ERDG-004

**R-ERDG-004** — `build_graph` MUST accept manifest nodes, columns and foreign keys as dicts that omit optional fields or hold `null` in them, and MUST then default them as `manifest-types` does: a node's `id` is its manifest key when `unique_id` is absent, `description` (node and column) is `""`, `tags` is `[]`, a column's `nullable` is `true`, a foreign key's `columns` and `referenced_columns` are `[]`, and its `optional` is `false`; given values (including `nullable: false`, `optional: true` and non-empty lists) are kept as given.
