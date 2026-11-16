# AC-SNOW-003

Covers: R-SNOW-003
Kind: generated-test

```gherkin
Given dialect() bound to a manifest holding node customer (database dw, schema core, column id bigint) and node core.orders (database dw) with columns id bigint identity not null and customer_id bigint, primary key pk_orders [id], foreign key fk_orders_customer [customer_id] -> dw.core.customer [id], description "Orders", physical {"snowflake": {"rely_constraints": true}}, modes all informational
When create_table is called
Then the first statement is "CREATE TABLE dw.core.orders (\n  id NUMBER(38,0) IDENTITY(1,1) NOT NULL,\n  customer_id NUMBER(38,0),\n  CONSTRAINT pk_orders PRIMARY KEY (id) NOT ENFORCED RELY,\n  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES dw.core.customer (id) NOT ENFORCED RELY\n)" and the second "COMMENT ON TABLE dw.core.orders IS 'Orders'"
```
