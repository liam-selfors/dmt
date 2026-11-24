# AC-PLAN-002

Covers: R-PLAN-003
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect, an empty catalog, and a manifest with entities core.orders (references core.customer, index ix_orders_c), core.customer, and sales.region (description "R")
When plan is called
Then the steps are exactly: create_schema core, create_schema sales, then create_table steps with customer before orders and region, each numbered from 1 with classification additive; there are no index or metadata steps, the orders create_table step's SQL includes the CREATE INDEX of ix_orders_c, and region's includes its COMMENT ON TABLE
```
