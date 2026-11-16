# AC-DBTI-001

Covers: R-DBTI-001
Kind: generated-test

```gherkin
Given a dbt manifest.json (dbt_schema_version ".../manifest/v12.json") with source core.customer (database DW, schema CORE), models stg_customer (depends on that source, alias null, materialized view) and fct_orders (depends on stg_customer), and a seed
When read_dbt_manifest is called
Then sources has one entry with relation_key "dw.core.customer", models has stg_customer and fct_orders with their depends_on, and no seed appears
```
