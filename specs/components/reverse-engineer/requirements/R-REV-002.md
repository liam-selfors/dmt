# R-REV-002

**R-REV-002** — A foreign key MUST be written with `columns`, `references: ref('<target name>')`, `referenced_columns`, `on_delete`/`on_update` when not `no_action`, and `enforcement: <foreign_key_enforcement>` last when that argument is given, where the target is the catalog node its `ref_unique_id` names. A foreign key whose target is not in the catalog MUST still be written with the target's table name and add nothing else.
