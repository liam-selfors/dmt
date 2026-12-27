# AC-PLAN-003

Covers: R-PLAN-003
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect, a catalog with core.orders (columns id, legacy; foreign key fk_old to core.old) and core.old (in previous), and a manifest where orders gains column note, drops legacy, has new foreign key fk_orders_customer to new entity customer, and old is removed
When plan is called
Then the steps are ordered: create_schema core (CREATE SCHEMA IF NOT EXISTS, since customer is created there), drop_constraint fk_old (once: the diff drops it, since orders no longer has it, and orders is compared whether or not previous has it), create_table customer, alter_column add note, add_constraint fk_orders_customer, drop column legacy, drop table core.old; has_destructive is true and summary counts 3 additive (the create_schema step included), 2 safe (fk_old dropped, fk_orders_customer added to a table that exists), 2 destructive
```
