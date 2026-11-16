# AC-DUCK-005

Covers: R-DUCK-009
Kind: generated-test

```gherkin
Given in-memory DuckDB, a fresh schema s, and nodes customer (id bigint primary key, email string(320) not null unique, status string(10) default "'new'" with accepted_values ["new", "vip"], created_at timestamp_tz default current_timestamp, description "Customers") and orders (id bigint primary key, customer_id bigint not null with foreign key to customer, amount decimal(10,2), check "amount >= 0", index ix_orders_customer_id)
  with the dialect bound to a manifest holding these nodes
When the statements are executed, introspection_queries for ["s"] run, and build_catalog is called
Then the catalog matches per R-DUCK-009: orders has no foreign key (mode test), checks with expressions "amount >= 0" and "status IN ('new', 'vip')", index ix_orders_customer_id, customer description "Customers", and email in a unique key
```
