# AC-EXEC-010

Covers: R-EXEC-009
Kind: generated-test

The plan has four steps: 1 `CREATE TABLE t1 (x INTEGER)` (phase `create_table`), then three steps in phase `validate`, each its own change (distinct descriptions): 2 `CREATE TABLE v2 (x INTEGER)`, 3 `NOT VALID SQL`, 4 `CREATE TABLE v4 (x INTEGER)`.

```gherkin
Given a transactional connection (DuckDB) and that plan, with hooks_end ["CREATE TABLE h (x INTEGER)"]
When apply is called with manifest M
Then the result status is partial; step statuses are success, success, error, success; tables t1, h, v2 and v4 exist; the dmt_audit row has status partial and a manifest_json that parses to M; and read_previous returns M

Given the same plan with step 1 replaced by invalid SQL
When apply is called
Then the result status is error, step 1 is error and steps 2 to 4 are skipped, and no table v2 or v4 exists
```
