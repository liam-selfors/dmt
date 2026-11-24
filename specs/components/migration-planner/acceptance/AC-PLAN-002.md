# AC-PLAN-002

Covers: R-PLAN-003
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect, an empty catalog, and a manifest with entities core.orders (references core.customer, index ix_orders_c), core.customer, and sales.region (description "R")
When plan is called
Then there are exactly 7 steps, numbered 1 to 7, all additive: create_schema core, create_schema sales, then five create_table-phase steps (one per statement): the CREATE TABLE of customer before that of orders, the CREATE INDEX of ix_orders_c right after orders' CREATE TABLE, and region's CREATE TABLE followed by its COMMENT ON TABLE; there are no index or metadata phase steps
```
