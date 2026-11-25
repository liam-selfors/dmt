# AC-ITASK-001

Covers: R-ITASK-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile
When main runs ["import"], ["import", "warehouse", "--project-dir", dir, "--out", "m"], ["import", "ddl", "--project-dir", dir, "--dialect", "mysql", "--out", "m", "a.sql"], ["dbt", "export", "--project-dir", dir], ["dbt", "fly"], [], ["dbt"], ["import", "warehouse", "--project-dir", dir, "--schema", "main"], ["import", "ddl", "--project-dir", dir, "--out", "x", "a.sql"], ["import", "ddl", "--project-dir", dir, "--dialect", "postgres", "a.sql"], ["dbt", "lineage", "--project-dir", dir], and the abbreviated flags ["import", "warehouse", "--project-dir", dir, "--schema", "main", "--out", "w", "--overw"], ["import", "ddl", "--project-dir", dir, "--dialect", "postgres", "--out", "q", "--default-sch", "x", "a.sql"], ["dbt", "export", "--project-dir", dir, "--out", "d", "--contr"], ["dbt", "lineage", "--project-dir", dir, "--dbt-man", "m.json"] (a.sql and m.json exist)
Then each returns 3 with a usage message on stderr
```
