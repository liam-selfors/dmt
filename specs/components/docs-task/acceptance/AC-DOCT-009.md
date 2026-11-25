# AC-DOCT-009

Covers: R-DOCT-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer (customer_id bigint not null primary key pk_customer, email string) and orders (order_id bigint not null primary key pk_orders, customer_id bigint not null, foreign key fk_orders_customer to ref('customer')), main(["erd", "export", "--project-dir", dir, "--format", "dot"]) already run once, and the loaded erd_exporters module's export monkeypatched to record the graph it is given and return ""
When main(["erd", "export", "--project-dir", dir, "--format", "dot", "-s", "orders"]) runs, then with "-s", "+orders", then without a selection
Then the recorded graphs have node ids [entity.shop.orders] and no edges; then node ids entity.shop.customer and entity.shop.orders and exactly one edge, from orders to customer, named fk_orders_customer; then both nodes and that one edge
```
