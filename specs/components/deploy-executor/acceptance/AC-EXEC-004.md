# AC-EXEC-004

Covers: R-EXEC-004
Kind: generated-test

```gherkin
Given a transactional connection (DuckDB) and a plan of three steps where step 2 is invalid SQL
When apply is called with allow_destructive True
Then the result status is error, steps are rolled_back, error, skipped, the table created by step 1 does not exist; and with a BaseDialect subclass whose transactional_ddl is false the steps are success, error, skipped and step 1's table exists
```
