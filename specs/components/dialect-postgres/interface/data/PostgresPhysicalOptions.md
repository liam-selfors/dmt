# PostgreSQL physical options

`physical.postgres` keys:

| Key | Type | Rendering |
| --- | --- | --- |
| `unlogged` | bool | `CREATE UNLOGGED TABLE` instead of `CREATE TABLE` |
| `fillfactor` | int, 10–100 | table options ` WITH (fillfactor=<n>)` |
| `tablespace` | name | table options ` TABLESPACE <quoted name>` (after `WITH`) |
