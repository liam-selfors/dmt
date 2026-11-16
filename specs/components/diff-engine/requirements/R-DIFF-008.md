# R-DIFF-008

**R-DIFF-008** — Every catalog primary key, unique key, foreign key or check of a matched node that no desired declared constraint matched MUST produce `drop_constraint` with `detail.name` the catalog name. A constraint whose mode is `test` is never expected in the catalog, so an existing match MUST be dropped this way.
