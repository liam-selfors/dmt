# AC-ITASK-009

Covers: R-ITASK-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and entity orders whose foreign key references ref('missing_entity')
When main(["dbt", "export", "--project-dir", dir, "--out", "dbt"]) runs
Then it returns 1, its stderr contains "missing_entity", and no dbt directory is created
```
