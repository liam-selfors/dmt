# AC-ITASK-004

Covers: R-ITASK-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and entities customer and orders (orders references customer)
When main(["dbt", "export", "--project-dir", dir, "--out", "dbt"]) runs, again, and again with "--overwrite", "--contracts"
Then the first returns 0 and writes dbt/sources/<schema>.yml; the second returns 1; the third returns 0 and also writes dbt/models/<schema>/stg_orders.sql
```
