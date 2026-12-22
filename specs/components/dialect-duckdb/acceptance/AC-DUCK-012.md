# AC-DUCK-012

Covers: R-DUCK-011
Kind: generated-test

```gherkin
Given node main.t created by create_table on in-memory DuckDB with columns id bigint and name string, primary key pk_t [id], all modes native, and the rows (10, 'a') and (20, 'b')
When add_column is called for the column seq bigint identity not null, and its statements are executed
Then the statements are "CREATE SEQUENCE IF NOT EXISTS main.t_seq_seq", one ALTER TABLE ... ADD COLUMN whose text has "nextval('main.t_seq_seq')" and neither "IDENTITY" nor "NOT NULL", and one ending "ALTER COLUMN seq SET NOT NULL"
And the two rows have seq 1 and 2, a row inserted with only id 30 and name 'c' gets seq 3, inserting a row with seq NULL fails, and build_catalog reports seq with identity True, nullable False and default None
And the same on an empty table succeeds, and add_column for the column note string (not identity) returns the one ALTER TABLE statement it returned before
```
