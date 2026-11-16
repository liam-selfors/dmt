# R-CONF-003

**R-CONF-003** — `main` MUST create the scratch schema, then run the checks of `interface/data/ReferenceModel.md` in order with `migration-planner` (empty catalog, no previous), `deploy-executor` `apply` (audit schema = the scratch schema), `catalog-introspector`, a second plan against the new catalog with the applied manifest as previous, inserts through the connection, and `integrity-tests`; a check that raises or fails MUST be reported `FAIL <check>: <reason>` and the remaining checks except `cleanup` skipped (`SKIP <check>`).
