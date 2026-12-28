# AC-DIFF-018

Covers: R-DIFF-014
Kind: generated-test

Entity `orders` in schema `core` has columns `id` integer (primary key `pk_orders`), `customer_id` integer and `amount` integer, foreign key `fk_orders_customer` [`customer_id`] to `customer` (schema `core`, primary key `pk_customer` [`id`]) [`id`], and check `ck_orders_1` `amount >= 0`. The dialect has `constraint_names` true; previous equals the manifest. The catalog holds both tables with the same columns and constraints, except that its `core.orders` check is spelled `CK_ORDERS_1`, and its `core.orders` node has `meta.unvalidated_constraints` `["fk_orders_customer", "CK_ORDERS_1"]`.

```gherkin
Given modes native for every constraint
When diff is called
Then the changes are exactly validate_constraint for fk_orders_customer (constraint_kind foreign_key, detail {"name": "fk_orders_customer"}, message "validate foreign_key fk_orders_customer on core.orders", classification safe) and validate_constraint for ck_orders_1 (constraint_kind check, detail {"name": "CK_ORDERS_1"})

Given the same, but the desired check ck_orders_1 is "amount > 0" and the previous check ck_orders_1 is "amount >= 0"
When diff is called
Then there is no validate_constraint for ck_orders_1 (it is dropped and added) and there is one for fk_orders_customer

Given the same, but the mode of fk_orders_customer is informational
When diff is called
Then there is no validate_constraint for fk_orders_customer

Given the catalog orders node without meta.unvalidated_constraints
When diff is called
Then there are no changes
```
