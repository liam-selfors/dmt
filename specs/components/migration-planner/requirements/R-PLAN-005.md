# R-PLAN-005

**R-PLAN-005** — When the dialect raises `UnsupportedOperation` while rendering any change of an existing table, all of that table's changes MUST be replaced by one `rebuild_table` change (classification `destructive`, reason `<kind> not supported on <dialect>`) rendered with `dialect.rebuild_table(catalog_node, desired_node, modes)`, and a warning naming the table and reason added. If rebuilding also raises, `plan` MUST raise `PlanError`.
