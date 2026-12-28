# AC-DIFF-037

Covers: R-DIFF-006
Kind: generated-test

```gherkin
Given BaseDialect, every mode native, a catalog holding core.customer (id integer, primary key pk_customer [id]) and core.orders (id integer, customer_id integer nullable, no keys or checks), every id column not nullable on both sides,, and a manifest that keeps both tables and gives orders the primary key pk_orders [id], the unique key uq_orders_ref [customer_id], the foreign key fk_orders_customer [customer_id] to customer [id] and the check ck_orders_1 "id > 0", makes customer_id not nullable, and has the new entity core.items (id integer, check ck_items_1 "id > 0")
When diff is called
Then there are exactly four add_constraint changes and one alter_column_nullable, all for core.orders and all classified safe, and one create_table for core.items, classified additive; ck_items_1 is part of that create_table, so it has no add_constraint
```
