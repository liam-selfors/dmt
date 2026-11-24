# AC-DUCK-008

Covers: R-DUCK-010
Kind: generated-test

Node `o` is `core.orders` (id bigint primary key, amount decimal(10,2), note string) with index `ix_amount` [amount] and description "x". DuckDB refuses most `ALTER TABLE` statements on an indexed table (`index_blocks_alter`), so the table is created without indexes and the index is created and dropped between the alters, as `migration-planner` orders them.

```gherkin
Given in-memory DuckDB and dialect() d
When each statement of create_schema, create_table(o, modes, indexes=False), add_column, rename_column, alter_column_type (to decimal(12,2)), alter_column_nullable, alter_column_default, create_index, drop_index, comment_column, rename_table, drop_column and drop_table is parsed with sqlglot (read duckdb) and executed in order
Then every parse and execution succeeds, and grant returns []
```

