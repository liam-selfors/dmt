# AC-DCORE-016

Covers: R-DCORE-010
Kind: generated-test

Entity `orders` in schema `core` has foreign key `fk_orders_customer` [`customer_id`] to `customer` (schema `core`) [`id`] and check `ck_orders_1` `amount >= 0`; the dialect is bound to a manifest holding both nodes.

```gherkin
Given BaseDialect
When add_constraint is called for fk_orders_customer (mode native) with not_valid True, and for ck_orders_1 (mode native) without not_valid, and validate_constraint(orders, "foreign_key", "fk_orders_customer") is called
Then the results are ["ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT VALID"], ["ALTER TABLE core.orders ADD CONSTRAINT ck_orders_1 CHECK (amount >= 0)"] and ["ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"], and capabilities.not_valid is false

Given rows for tables core.orders and core.customer, foreign_keys rows for fk_orders_customer on orders with is_validated false, checks rows ck_orders_2 with is_validated "NO" and ck_orders_1 with is_validated true on orders, and a checks row ck_customer_1 on customer with no is_validated column
When build_catalog is called
Then table.core.orders has meta.unvalidated_constraints ["fk_orders_customer", "ck_orders_2"] and table.core.customer has no unvalidated_constraints key in meta
```
