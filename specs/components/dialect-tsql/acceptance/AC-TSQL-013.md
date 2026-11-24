# AC-TSQL-013

Covers: R-TSQL-001
Kind: generated-test

Fields not listed equal the `dialect-core` base value (`grants`, `rename_table`, `constraint_names`, `drop_constraint` true; `index_blocks_alter` false), and `max_identifier_length` is 128 for every variant.

```gherkin
Given dialect("sqlserver"), dialect("synapse") and dialect("fabric")
When their capabilities are read
Then sqlserver has modes native for all four kinds, defaults native for all four, inline and alter_add true for all four, and fk_actions, transactional_ddl, indexes, identity, comments, alter_type and rename_column all true
And synapse has modes primary_key and unique ["informational"], foreign_key and check []; defaults primary_key and unique informational, foreign_key and check test; inline and alter_add each true for primary_key and unique and false for foreign_key and check; fk_actions false, transactional_ddl false, indexes true, identity true, comments false, alter_type true, rename_column true
And fabric has modes primary_key, unique and foreign_key ["informational"], check []; defaults those three informational, check test; inline false for all four; alter_add true for primary_key, unique and foreign_key and false for check; fk_actions, transactional_ddl, indexes, identity, comments, alter_type and rename_column all false
```
