# `Capabilities`

```json
{"dialect": "ansi",
 "modes": {"primary_key": ["native"], "unique": ["native"],
           "foreign_key": ["native"], "check": ["native"]},
 "defaults": {"primary_key": "native", "unique": "native",
              "foreign_key": "native", "check": "native"},
 "inline": {"primary_key": true, "unique": true, "foreign_key": true, "check": true},
 "alter_add": {"primary_key": true, "unique": true, "foreign_key": true, "check": true},
 "fk_actions": true, "transactional_ddl": true, "indexes": true,
 "identity": true, "comments": true, "grants": true, "rename_column": true,
 "rename_table": true, "alter_type": true, "constraint_names": true,
 "drop_constraint": true, "index_blocks_alter": false, "not_valid": false,
 "max_identifier_length": 63}
```

`dialect` is the owning dialect's name, used in messages. `modes[kind]` lists the modes the platform can declare for that kind,
from `native` and `informational` (`test` is always possible and never
listed). `defaults[kind]` is the mode `auto` resolves to and is one of
`modes[kind]` or `test`. `inline[kind]`: the constraint may appear inside
`CREATE TABLE`. `alter_add[kind]`: it may be added to an existing table.
`fk_actions`: `ON DELETE`/`ON UPDATE` actions are supported (natively
enforced foreign keys only). `constraint_names`: the platform keeps the constraint names dmt gives (false means introspected names are platform-generated). `drop_constraint`: `ALTER TABLE ... DROP CONSTRAINT` is supported. `index_blocks_alter`: the platform refuses `rename_table`, `rename_column`, `drop_column`, `alter_column_type` and `alter_column_nullable` on a table that has an index, so a migration drops the table's indexes first and recreates them afterwards (`migration-planner`). `not_valid`: a check or foreign key can be added to an existing table without checking the rows already in it, and checked later with `validate_constraint` (PostgreSQL's `NOT VALID` and `VALIDATE CONSTRAINT`). The `BaseDialect` value is the one shown.
