# R-PLAN-008

**R-PLAN-008** — `write_plan` MUST write `<target_dir>/plan.json` (`plan_to_dict`, 2-space indent, trailing newline) and `<target_dir>/plan.sql` (`render_sql`), creating the directory; `read_plan` MUST rebuild the `Plan` from a `plan.json` and raise `PlanError` for a missing file or wrong `dmt_schema_version`.
