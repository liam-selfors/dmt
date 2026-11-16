# AC-TSQL-003

Covers: R-TSQL-003
Kind: generated-test

```gherkin
Given dialect() bound to a manifest holding core.customer (id bigint) and node core.orders (id bigint identity not null, flag boolean default "true", customer_id bigint; primary key pk_orders [id]; foreign key fk_orders_customer -> customer [id] on_delete cascade), modes native
When create_table is called
Then the first statement is "CREATE TABLE core.orders (\n  id BIGINT IDENTITY(1,1) NOT NULL,\n  flag BIT CONSTRAINT df_orders_flag DEFAULT 1 NULL,\n  customer_id BIGINT NULL,\n  CONSTRAINT pk_orders PRIMARY KEY (id),\n  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) ON DELETE CASCADE\n)"
```
