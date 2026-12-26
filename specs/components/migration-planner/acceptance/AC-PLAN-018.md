# AC-PLAN-018

Covers: R-PLAN-013
Kind: generated-test

`Nv` is a `BaseDialect` subclass whose capabilities equal the base's except `not_valid` true. The catalog holds `core.customer` (column `id` bigint, primary key `pk_customer`) and `core.orders` (columns `id` bigint, `customer_id` bigint, `amount` integer; primary key `pk_orders`). The manifest keeps both tables and gives `orders` foreign key `fk_orders_customer` [`customer_id`] to `customer` [`id`], check `ck_orders_1` `amount >= 0` and unique key `uq_orders_amount` [`amount`], and creates `core.items` (column `id` bigint, check `ck_items_1` `id > 0`). Every mode is native.

```gherkin
Given Nv() and that manifest with defaults constraint_validation "deferred"
When plan is called
Then the add_constraint steps for fk_orders_customer and ck_orders_1 end with " NOT VALID", the step for uq_orders_amount and the create_table of core.items do not contain "NOT VALID"; the last two steps are in phase validate with kind validate_constraint and classification safe, their sql "ALTER TABLE core.orders VALIDATE CONSTRAINT ck_orders_1" and "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer" and their descriptions "validate check ck_orders_1 on core.orders" and "validate foreign_key fk_orders_customer on core.orders"; and summary is {"additive": 2, "safe": 5, "destructive": 0}, the additive ones being the schema and core.items

Given Nv() and that manifest with defaults constraint_validation "immediate", and again with no constraint_validation key in defaults
When plan is called
Then no step contains "NOT VALID" and no step is in phase validate
```
