# AC-TSQL-005

Covers: R-TSQL-004
Kind: generated-test

```gherkin
Given dialect("fabric") bound to a manifest holding core.customer and node core.orders (id bigint not null, customer_id bigint; primary key pk_orders [id]; unique key uq_orders_customer_id; foreign key fk_orders_customer -> customer [id]), modes informational
When create_table is called
Then the CREATE TABLE has only column items, followed by "ALTER TABLE core.orders ADD CONSTRAINT pk_orders PRIMARY KEY NONCLUSTERED (id) NOT ENFORCED", "ALTER TABLE core.orders ADD CONSTRAINT uq_orders_customer_id UNIQUE NONCLUSTERED (customer_id) NOT ENFORCED" and "ALTER TABLE core.orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) NOT ENFORCED"
```
