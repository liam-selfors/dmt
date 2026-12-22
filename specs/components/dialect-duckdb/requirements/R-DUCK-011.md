# R-DUCK-011

**R-DUCK-011** — DuckDB takes neither an identity clause in `ADD COLUMN`, nor, inside a transaction on a table that has rows, a `NOT NULL` added to a new column, inline or by `SET NOT NULL` ("Cannot create index with outstanding updates") (#48). So `add_column` for a column with `identity: true` MUST:
- when the column is nullable, return `CREATE SEQUENCE IF NOT EXISTS <schema>.<table>_<column>_seq` (named as in R-DUCK-005) and then `ALTER TABLE <relation> ADD COLUMN <column> <type> DEFAULT nextval('<schema>.<table>_<column>_seq')`, with no identity clause; existing rows get the sequence's next values;
- when the column is not nullable, raise `UnsupportedOperation` with the message `add_column of a required identity column is not supported on duckdb`, so that the planner rebuilds the table (migration-planner R-PLAN-005), which creates the column as `create_table` does.

`add_column` for any other column is unchanged.
