# AC-DUCK-004

Covers: R-DUCK-005
Kind: generated-test

```gherkin
Given node main.t with columns id bigint identity not null and name string, primary key pk_t [id], all modes native
When create_table is called, its statements executed on in-memory DuckDB, two rows inserted with only name given, and the table introspected
Then the first statement is "CREATE SEQUENCE IF NOT EXISTS main.t_id_seq", the ids are 1 and 2, and build_catalog reports id with identity True and default None; drop_table ends with "DROP SEQUENCE IF EXISTS main.t_id_seq"
```
