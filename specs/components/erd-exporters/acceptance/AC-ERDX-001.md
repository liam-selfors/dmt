# AC-ERDX-001

Covers: R-ERDX-001
Kind: generated-test

```gherkin
Given a graph with customer (id bigint pk, email string(320) unique) and orders (id bigint pk, customer_id bigint fk not nullable, amount decimal(10,2)) and edge fk_orders_customer many_to_one optional false
When export(graph, "mermaid") is called
Then the output is "erDiagram\n  customer {\n    bigint id PK\n    string_320 email UK\n  }\n  orders {\n    bigint id PK\n    bigint customer_id FK\n    decimal_10_2 amount\n  }\n  customer ||--|{ orders : \"fk_orders_customer\"\n"
```
