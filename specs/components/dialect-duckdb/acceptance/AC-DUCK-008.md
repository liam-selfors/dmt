# AC-DUCK-008

Covers: R-DUCK-010
Kind: generated-test

```gherkin
Given in-memory DuckDB and node core.orders (id bigint primary key, amount decimal(10,2), note string) with an index on [amount] and description "x"
When each statement of create_schema, create_table, add_column, rename_column, alter_column_type (to decimal(12,2)), alter_column_nullable, alter_column_default, create_index, drop_index, comment_column, rename_table, drop_column and drop_table is parsed with sqlglot (read duckdb) and executed in order
Then every parse and execution succeeds and grant returns []
```
