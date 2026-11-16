# R-PLAN-001

**R-PLAN-001** — `plan` MUST call `dialect-core`'s `resolve_enforcement` for every entity with `strict` = the argument or `manifest.defaults["strict_constraints"]`, and `dialect.validate_physical` with the entity's options for the dialect (`physical[<variant or name>]`, `{}` when absent). If any error or message results, it MUST raise `PlanError` with all of them, each prefixed with the entity unique id.
