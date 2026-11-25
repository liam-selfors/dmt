# AC-DOCT-005

Covers: R-DOCT-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer (customer_id bigint not null primary key pk_customer, email string) and orders (order_id bigint not null primary key pk_orders, customer_id bigint not null, foreign key fk_orders_customer to ref('customer'))
When main(["erd", "export", "--project-dir", dir, "--format", "mermaid"]) runs, then with "--column-mode", "keys", then with "--column-mode", "none"
Then the first output has column lines for customer_id, email and order_id; the second has customer_id and order_id but no email line; the third has the customer and orders blocks with no column lines and still the fk_orders_customer relationship line
```
