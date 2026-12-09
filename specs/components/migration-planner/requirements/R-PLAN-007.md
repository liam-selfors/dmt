# R-PLAN-007

**R-PLAN-007** — `Plan` MUST carry `summary` (the number of `group_steps` groups of its steps per classification, every group counted, the planner's own steps such as `create_schema` included, so the header of `render_sql` counts exactly the groups it lists), `has_destructive` (true when any planned change is destructive), `enforcement`, `warnings` (the diff's plus the planner's) and `unmanaged` (the diff's), with `metadata` from `manifest-types` `new_metadata` and steps numbered from 1.
