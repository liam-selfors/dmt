# AC-PG-011

Covers: R-PG-011
Kind: generated-test

```gherkin
Given dialect() bound to a manifest holding nodes customer (schema core, id bigint primary key) and orders (schema core, id bigint primary key, amount integer, check ck_orders_1 "amount >= 0")
When validate_constraint(orders, "check", "ck_orders_1") is called
Then the result is ["SET LOCAL statement_timeout = 0", "ALTER TABLE core.orders VALIDATE CONSTRAINT ck_orders_1"]
```
