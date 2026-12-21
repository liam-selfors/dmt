# AC-PG-012

Covers: R-PG-007
Kind: generated-test

```gherkin
Given a live server at VAR-DMT-TEST-POSTGRES-DSN (skipped when unset) and, in a fresh schema, tables customer (id bigint primary key) and orders (id bigint primary key, customer_id bigint, amount integer), a customer row (1) and an orders row (1, 99, -5), with the dialect bound to a manifest whose orders node has foreign key fk_orders_customer [customer_id] to customer [id] and check ck_orders_1 "amount >= 0"
When add_constraint is executed with not_valid True for fk_orders_customer and for ck_orders_1, and introspection_queries runs and its rows go to build_catalog
Then both statements succeed, the orders table node has meta.unvalidated_constraints ["fk_orders_customer", "ck_orders_1"], and an INSERT of orders row (2, 98, 1) fails with a foreign key violation
When the orders row (1, 99, -5) is deleted, validate_constraint is executed for both constraints inside one transaction, and introspection runs again
Then the validation succeeds and the orders node has no unvalidated_constraints key in meta
```
