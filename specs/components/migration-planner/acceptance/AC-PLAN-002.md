# AC-PLAN-002

Covers: R-PLAN-003
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect, an empty catalog, and a manifest with entities core.orders (references core.customer, index ix_orders_c), core.customer, and sales.region (description "R")
When plan is called
Then the step phases in order are create_schema core, create_schema sales, create_table for customer before orders and region, index, metadata (comment on region), each step numbered from 1 with classification additive
```
