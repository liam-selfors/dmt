# R-EXEC-006

**R-EXEC-006** — `read_previous` MUST return the manifest parsed from `manifest_json` of the most recent (`finished_at`) `success` or `partial` row for the project and target, using `dialect.limit_query(..., 1)`, and `None` when there is none or the audit table query fails.
