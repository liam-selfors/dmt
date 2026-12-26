# R-PLAN-021

**R-PLAN-021** — On a dialect named `postgres`, when the catalog's `platform` has `postgres.schemas`, a schema exists when its name, as written or as `dialect.fold_identifier` gives it, is in that list, and `plan` MUST leave out the `create_schema` step (R-PLAN-003) of every schema that exists, so a plan whose entities all go into existing schemas has no `create_schema` step. With any other dialect, or a catalog whose `platform` is `None` or has no `postgres.schemas` (an offline plan), every `create_schema` step is kept as before (D19).
