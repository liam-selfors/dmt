# AC-DDL-002

Covers: R-DDL-002
Kind: generated-test

```gherkin
Given DDL creating customer and orders without constraints, then "ALTER TABLE orders ADD CONSTRAINT fk1 FOREIGN KEY (customer_id) REFERENCES customer (id) ON DELETE CASCADE;", "CREATE INDEX ix_o ON orders (customer_id);", "COMMENT ON TABLE orders IS 'Orders';" and "ALTER TABLE ghost ADD PRIMARY KEY (id);"
When import_ddl(text, "postgres", default_schema="public") is called
Then orders has foreign key fk1 to table.public.customer with on_delete cascade, index ix_o and description "Orders", and warnings mention "unknown table ghost"
```
