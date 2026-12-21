# AC-PLAN-022

Covers: R-PLAN-004
Kind: generated-test

```gherkin
Given BaseDialect, an empty catalog, and entities core.orders with foreign keys fk_self on [parent_id] to core.orders and fk_item on [item_id] to core.item, and core.item with foreign key fk_order on [order_id] to core.orders, all native
When plan is called
Then each of fk_self, fk_item and fk_order is declared by exactly one statement of the plan
```
