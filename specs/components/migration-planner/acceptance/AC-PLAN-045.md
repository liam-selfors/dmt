# AC-PLAN-045

Covers: R-PLAN-004
Kind: generated-test

```gherkin
Given BaseDialect, every mode native, an empty catalog, and new entities core.orders (id integer primary key, item_id integer) with the foreign key fk_item on [item_id] to core.item, and core.item (id integer primary key, order_id integer) with the foreign key fk_order on [order_id] to core.orders
When plan is called
Then cyclic_foreign_keys gives both keys, since each lies on the cycle, so both are added after the two tables are created; the add_constraint steps of fk_item and fk_order are each classified additive with can_be_refused false, every step of the plan is classified additive, has_destructive is false, and the summary counts no safe and no destructive changes
```
