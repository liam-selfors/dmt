# AC-DUCK-014

Covers: R-DUCK-013
Kind: generated-test

```gherkin
Given on in-memory DuckDB, made by this dialect's create_table with all modes native, main.subject (id bigint primary key) and main.owner (id bigint primary key) holding ids 1 and 2, and main.stake with columns id bigint primary key, sid bigint and oid bigint, foreign key fk_sub [sid] to subject [id] and foreign key fk_own [oid] to owner [id], holding (1, 1, 1) and (2, 2, 2)
When rebuild_table(old = stake as introspected, new = stake with fk_sub's mode test and fk_own's mode native) is executed between BEGIN and COMMIT
Then nothing fails; stake keeps both rows; duckdb_constraints() lists exactly one FOREIGN KEY on stake, on oid referencing owner; inserting (3, 99, 1) succeeds; and inserting (4, 1, 99) fails as a foreign key violation
And when instead new is stake with both keys native and a new nullable column note string, the rebuild executes, both keys are listed on stake afterwards, and inserting (5, 99, 1, NULL) and (6, 1, 99, NULL) each fail as a foreign key violation
And when new is a table main.node (id bigint primary key, up bigint) with a native foreign key fk_up [up] to node [id], rebuild_table raises UnsupportedOperation whose message is "the foreign key fk_up references its own table, and DuckDB can't keep such a key through a rebuild; set its enforcement to test"; with fk_up's mode test it raises nothing
```
