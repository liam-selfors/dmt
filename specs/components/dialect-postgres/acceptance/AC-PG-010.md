# AC-PG-010

Covers: R-PG-010
Kind: generated-test

```gherkin
Given a live server and nodes customer (id bigint identity primary key, email string(320) not null with unique key uq_customer_email) and orders (id bigint primary key, customer_id bigint not null with foreign key fk_orders_customer to customer [id], amount decimal(10,2), index ix_orders_customer_id on [customer_id])
  with the dialect bound to a manifest holding these nodes
When every statement from create_table, add_column, drop_column, rename_column, alter_column_type, alter_column_nullable, alter_column_default, add_constraint, drop_constraint, create_index, drop_index, comment_table, comment_column, grant (to role PUBLIC), rename_table and drop_table is parsed with sqlglot (read postgres) and executed in order in a fresh schema
Then every parse and every execution succeeds, and an INSERT of an orders row with an unknown customer_id fails with a foreign key violation
```
