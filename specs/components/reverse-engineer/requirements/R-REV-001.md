# R-REV-001

**R-REV-001** — Each catalog `table` node MUST become one model file `<schema>/<name>.yml` holding `version: 1` and one entity with keys in this order, each written only when non-default: `name`, `schema`, `description`, `columns`, `primary_key`, `unique_keys`, `foreign_keys`, `checks`, `indexes`, per `model-schema`'s interface documents. Each column writes `name`, `type`, then `nullable: false` (only when not nullable and not a primary key column), `default`, `identity: true`, `description` when set.
