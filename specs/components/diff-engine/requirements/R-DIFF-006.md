# R-DIFF-006

**R-DIFF-006** — Every desired constraint whose mode in `modes` is `native` or `informational` MUST be matched to a catalog constraint structurally: primary key to the catalog primary key with equal column lists; unique key to a catalog unique key with equal column lists; foreign key to a catalog foreign key with equal columns, equal referenced relation key (of the `manifest` node its `ref_unique_id` names) and equal referenced columns; all comparisons case-insensitive. Unmatched desired constraints MUST produce `add_constraint` with `detail.mode`.
