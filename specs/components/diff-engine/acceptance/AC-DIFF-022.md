# AC-DIFF-022

Covers: R-DIFF-005 R-DIFF-006
Kind: generated-test

```gherkin
Given an entity core.orders with a native foreign key fk_orders_r on [customer_id] to source.shop.raw.customer (schema raw, name customer, column id), and a catalog holding only core.orders, whose foreign key fk_orders_r on [CUSTOMER_ID] has ref_unique_id "table.raw.customer" and referenced columns [ID]
When diff is called
Then there is no change
Given the same, but the catalog's ref_unique_id is "table.raw.client"
When diff is called
Then the changes are one drop_constraint and one add_constraint, both for fk_orders_r
Given a column id integer that is not identity and has no default, and a catalog column id that is identity with default "nextval('s')"
When diff is called
Then there is no change, and warnings holds "cannot change identity of core.orders.id"
```
