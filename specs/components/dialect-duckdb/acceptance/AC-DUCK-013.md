# AC-DUCK-013

Covers: R-DUCK-012
Kind: generated-test

```gherkin
Given node main.t created by create_table on in-memory DuckDB with columns id bigint identity not null, name string and code bigint identity nullable, primary key pk_t [id], unique uq_t_name [name], all modes native, and three rows inserted with only name given ('a', 'b', 'c')
When rebuild_table(old = t as introspected, new = t without uq_t_name) is executed between BEGIN and COMMIT
Then the rows keep ids 1, 2, 3; a row inserted with only name 'd' gets id 4; duckdb_sequences() lists exactly t_id_seq and t_code_seq in main; and build_catalog reports id and code with identity True and default None
And when main.t__dmt_new_id_seq is created by hand, with id's default switched to it, and the rebuild is run again, inserting 'e' gets id 5 and duckdb_sequences() again lists exactly t_id_seq and t_code_seq
And when the table's id is copied into a fresh table main.t2 by a rebuild whose sequence did not exist before (the old table built without identity, the new one with id identity), the next insert gets max(id) + 1
And drop_column(t, "code") executed then lists only t_id_seq; and drop_column(t, "name") executed ends with "DROP SEQUENCE IF EXISTS main.t_name_seq" and succeeds
```
