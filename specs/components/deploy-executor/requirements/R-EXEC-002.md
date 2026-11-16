# R-EXEC-002

**R-EXEC-002** — `apply` MUST first ensure the audit tables exist: run `dialect.create_schema(audit_schema)`, then the dialect's `tables` introspection query for `[audit_schema]`, and `create_table` (all modes native or the dialect's defaults, via `dialect-core` `resolve_enforcement`) for each of `audit_nodes` not present.
