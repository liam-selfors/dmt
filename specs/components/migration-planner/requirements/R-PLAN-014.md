# R-PLAN-014

**R-PLAN-014** — When the change set holds both a `rename_table` and a `rebuild_table` for one table, the plan MUST hold both steps, the rename first, and render the rebuild with `dialect.rebuild_table(old, desired_node, modes)` where `old` is the catalog node with its `name` replaced by the new name: by then the old name no longer exists. A rebuild that replaces a table's changes (R-PLAN-005), its rename included, has no rename step and uses the catalog node unchanged.
