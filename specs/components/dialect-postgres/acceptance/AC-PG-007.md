# AC-PG-007

Covers: R-PG-009
Kind: generated-test

```gherkin
Given a live server, a fresh schema, and nodes customer (id bigint identity primary key, email string(320) unique not null, status string(10) default "'new'", created_at timestamp_tz default current_timestamp, description "Customers") and orders (id bigint primary key, customer_id bigint not null references customer on_delete cascade, amount decimal(10,2) with check "amount >= 0", an index ix_orders_customer_id)
  with the dialect bound to a manifest holding these nodes
When each create_table/create_index statement is executed, introspection_queries runs, and build_catalog is called on the rows
Then the catalog has table.<schema>.customer and table.<schema>.orders whose columns, types, nullability, identity, defaults, description, keys, foreign key (to customer, on_delete cascade), check name ck_orders_1 and index ix_orders_customer_id equal the deployed nodes
```
