# R-DCORE-006

**R-DCORE-006** — `create_table` MUST render constraints in this item order after the columns: primary key, unique keys, checks (declared then accepted-value checks), foreign keys; each with `CONSTRAINT <quoted name> <constraint_body><mode_suffix>`. A constraint whose mode in `modes` is `test`, or whose name is absent from `modes`, MUST NOT be rendered. `modes` is the `modes` dict of a `ResolvedEnforcement`.
