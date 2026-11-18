# AC-DBTX-005

Covers: R-DBTX-001
Kind: generated-test

Plain-dict manifest, package `shop`, entities in schema `core` with database `wh`, empty descriptions and tags, no owner or subject area: `customer` (columns id bigint nullable false, email string(320) with no `nullable` key; primary key pk_customer [id]; unique keys uk_customer_email [email] and uk_customer_id_email [id, email]) and `orders` (columns id bigint nullable false, region_id bigint nullable false; primary key pk_orders [id]; foreign key fk_orders_region [region_id] → source `source.shop.erp.regions` [region_id]); plus that source (schema erp). Dialect: dialect-core `BaseDialect()`; `dbt_utils` not passed.

```gherkin
Given that manifest
When export(manifest, dialect) is called
Then the result has exactly the key "sources/core.yml", whose text is exactly the lines below joined by "\n" with a trailing "\n":
  version: 2 | sources: | - name: core |   schema: core |   database: wh |   tables: |   - name: customer |     meta: |       dmt: |         unique_id: entity.shop.customer |     data_tests: |     - dbt_utils.unique_combination_of_columns: |         arguments: |           combination_of_columns: |           - id |           - email |     columns: |     - name: id |       data_type: BIGINT |       data_tests: |       - not_null |       - unique |     - name: email |       data_type: VARCHAR(320) |       data_tests: |       - unique |   - name: orders |     meta: |       dmt: |         unique_id: entity.shop.orders |     columns: |     - name: id |       data_type: BIGINT |       data_tests: |       - not_null |       - unique |     - name: region_id |       data_type: BIGINT |       data_tests: |       - not_null
```

(In the expected text, ` | ` separates lines; leading spaces after a separator are part of the line.)
