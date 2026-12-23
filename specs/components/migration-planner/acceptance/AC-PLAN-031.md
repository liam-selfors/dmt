# AC-PLAN-031

Covers: R-PLAN-016
Kind: generated-test

The dialect is the duckdb dialect from dialect-registry. The catalog holds main.t with columns id bigint (not nullable) and name string, primary key pk_t [id].

```gherkin
Given the manifest for main.t with the column seq bigint identity, not nullable, added
When plan runs
Then the plan has one rebuild_table change for main.t, classified safe on the change and on every step, its reason "add_column not supported on duckdb", and has_destructive is false
And with seq nullable instead, the plan has no rebuild_table: an add_column step whose statements are the CREATE SEQUENCE and the ALTER TABLE ... ADD COLUMN of dialect-duckdb R-DUCK-011
```
