# R-DIFF-011

**R-DIFF-011** — When `previous` holds the entity and its `physical` options for the dialect's adapter (`physical[<dialect name, or the variant for tsql>]`) differ from the desired ones, the entity MUST produce `rebuild_table` with reason `physical options changed`, and no column or constraint changes.
