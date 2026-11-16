# AC-ITASK-001

Covers: R-ITASK-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile
When main runs ["import"], ["import", "warehouse", "--project-dir", dir, "--out", "m"], ["import", "ddl", "--project-dir", dir, "--dialect", "mysql", "--out", "m", "a.sql"], ["dbt", "export", "--project-dir", dir], ["dbt", "fly"]
Then each returns 3 with a usage message on stderr
```
