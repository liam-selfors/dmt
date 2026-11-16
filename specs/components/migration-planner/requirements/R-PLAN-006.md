# R-PLAN-006

**R-PLAN-006** — When `select` is given, only changes whose `unique_id` is in `select` MUST be planned, `drop_table` changes MUST be omitted, and the warning `drop_table changes are skipped when selecting` added if any were omitted.
