# AC-PLAN-021

Covers: R-PLAN-004 R-PLAN-015
Kind: generated-test

```gherkin
Given a dialect whose render_type raises UnsupportedOperation "no type time" for the logical type time, an empty catalog, and entities core.a and core.c with a column of type time and core.b without one
When plan is called
Then it raises PlanError whose messages are "core.a: no type time" and "core.c: no type time", in any order
Given BaseDialect, an empty catalog, and entities core.orders with foreign keys fk_self on [parent_id] to core.orders and fk_item on [item_id] to core.item, and core.item with foreign key fk_order on [order_id] to core.orders, all native
When plan is called
Then each of fk_self, fk_item and fk_order is declared by exactly one statement of the plan
```
