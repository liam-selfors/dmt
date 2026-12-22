# R-DCORE-011

**R-DCORE-011** — `build_catalog` MUST keep every constraint of a table even when several have one name: each `checks` row MUST give its own `Check`, in the order of the rows, and rows of `key_constraints` and of `foreign_keys` MUST be grouped by table, `constraint_name` and `constraint_id` (absent or null counts as one value), each group giving one constraint. DuckDB names a constraint after its columns, whatever name the DDL gave it, so two checks on one column have the same name there.
