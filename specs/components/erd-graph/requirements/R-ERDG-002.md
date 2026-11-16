# R-ERDG-002

**R-ERDG-002** — With `plan`, a node MUST get `change` `added` when the plan has a `create_table` step for it, `changed` when it has any other step, and each `drop_table` step MUST add a node `{"id": "dropped:<relation_key>", "name": <table part>, "schema": <schema part>, "resource_type": "entity", "relation_key": ..., "columns": [], "change": "dropped"}` (other fields defaulted). Each edge MUST take `mode` from `plan.enforcement[<child id>][<fk name>]`.
