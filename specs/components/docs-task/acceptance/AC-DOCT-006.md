# AC-DOCT-006

Covers: R-DOCT-002
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer (customer_id bigint not null primary key pk_customer, email string) and orders (order_id bigint not null primary key pk_orders, customer_id bigint not null, foreign key fk_orders_customer to ref('customer'))
When main(["docs", "generate", "--project-dir", dir, "--catalog"]) runs; then on a copy whose target is postgres at 127.0.0.1 port 1 (connect_retries 0); then on a copy whose foreign key references ref('missing_entity') without --catalog
Then the first returns 0 and writes target/catalog.json; the second returns 4 with a non-empty stderr and writes no docs; the third returns 1 and its stderr contains "missing_entity"
```
