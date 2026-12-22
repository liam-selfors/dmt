# AC-DUCK-012

Covers: R-DUCK-011
Kind: generated-test

```gherkin
Given node main.t created by create_table on in-memory DuckDB with columns id bigint and name string, primary key pk_t [id], all modes native, and the rows (10, 'a') and (20, 'b')
When add_column is called for the column seq bigint identity nullable, and its statements are executed between BEGIN and COMMIT
Then the statements are "CREATE SEQUENCE IF NOT EXISTS main.t_seq_seq" and one ALTER TABLE ... ADD COLUMN whose text has "nextval('main.t_seq_seq')" and not "IDENTITY"; the two rows have seq 1 and 2; a row inserted with only id 30 and name 'c' gets seq 3; and build_catalog reports seq with identity True and default None
And add_column for the column seq2 bigint identity not nullable raises UnsupportedOperation whose message is "add_column of a required identity column is not supported on duckdb"
And add_column for the column note string (not identity) returns one statement, "ALTER TABLE main.t ADD COLUMN note VARCHAR"
```
