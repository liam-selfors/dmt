# R-DIFF-009

**R-DIFF-009** — Indexes MUST be matched by name case-insensitively; a desired index absent from the catalog MUST produce `add_index`, a catalog index absent from the desired node `drop_index`, and a name match with different columns both. Indexes are compared only when `capabilities.indexes` is true.
