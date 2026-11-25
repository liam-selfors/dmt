# AC-DOCT-008

Covers: R-DOCT-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer (customer_id bigint not null primary key pk_customer, email string) and orders (order_id bigint not null primary key pk_orders, customer_id bigint not null, foreign key fk_orders_customer to ref('customer')), and a dbt manifest.json with metadata.dbt_schema_version "https://schemas.getdbt.com/dbt/manifest/v12.json", source "source.jaffle.raw.customer" (database dev, schema main, name and identifier customer, source_name raw) and model "model.jaffle.stg_customer" (database dev, schema main, name stg_customer, depending on that source)
When main(["docs", "generate", "--project-dir", dir, "--dbt-manifest", <that file>]) runs
Then it returns 0 and in target/docs/graph.json (under "graph") node entity.shop.customer has dbt {"sources": ["source.jaffle.raw.customer"], "models": ["model.jaffle.stg_customer"]} and entity.shop.orders has dbt {"sources": [], "models": []}
```
