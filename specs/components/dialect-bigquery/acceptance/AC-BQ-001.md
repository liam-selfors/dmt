# AC-BQ-001

Covers: R-BQ-001
Kind: generated-test

```gherkin
Given dialect() bound to a manifest holding node orders (database my-proj, schema core) and customer (same dataset)
When resolve_enforcement runs on orders (primary key pk_orders, unique key uq_orders_ref, foreign key fk_orders_customer, check ck_orders_1, all auto) and relation(orders) is called
Then the modes are informational, test, informational, test and the relation is "`my-proj`.core.orders"
```
