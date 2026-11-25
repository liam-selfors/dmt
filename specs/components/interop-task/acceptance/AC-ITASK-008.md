# AC-ITASK-008

Covers: R-ITASK-005
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile (schema main) and entities customer and orders (orders references customer), and a dbt manifest.json (dbt_schema_version manifest v12) whose only entry is source "source.j.raw.orders" (database dev, schema main, name and identifier orders, source_name raw)
When main(["dbt", "lineage", "--project-dir", dir, "--dbt-manifest", <that file>]) runs, and with "--dbt-manifest", "nope.json"
Then the first returns 0 and prints exactly the line "orders: 1 source(s), 0 model(s)"; the second returns 1 with a non-empty stderr
```
