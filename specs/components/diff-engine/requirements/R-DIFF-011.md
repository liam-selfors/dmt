# R-DIFF-011

**R-DIFF-011** — When `previous` holds the entity and its `physical` options for the dialect's adapter (`physical[<dialect name, or the variant for tsql>]`) differ from the desired ones (absent, null and `{}` are the same: no options), the entity MUST produce `rebuild_table` with reason `physical options changed`, and no other change but its `rename_table` when it was matched through `renamed_from` (R-DIFF-001) and grants (R-DIFF-010): the rebuild itself creates the desired columns, constraints, indexes and comments.
