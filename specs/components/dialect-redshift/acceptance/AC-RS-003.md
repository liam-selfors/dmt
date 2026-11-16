# AC-RS-003

Covers: R-RS-003
Kind: generated-test

```gherkin
Given dialect() bound to a manifest holding core.customer (id bigint) and core.orders (id bigint identity not null, customer_id bigint, note string(20); primary key pk_orders [id]; foreign key fk_orders_customer -> customer [id] on_delete cascade), modes informational
When create_table, alter_column_type(note string(40), old=note string(20)), alter_column_type(id as decimal(20,0), old=id bigint) and alter_column_nullable are called
Then create_table first statement is "CREATE TABLE core.orders (\n  id BIGINT IDENTITY(1,1) NOT NULL,\n  customer_id BIGINT,\n  note VARCHAR(20),\n  CONSTRAINT pk_orders PRIMARY KEY (id),\n  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id)\n)",
  the VARCHAR change is ["ALTER TABLE core.orders ALTER COLUMN note TYPE VARCHAR(40)"], and the other two raise UnsupportedOperation
```
