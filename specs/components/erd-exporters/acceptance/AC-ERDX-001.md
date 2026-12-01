# AC-ERDX-001

Covers: R-ERDX-001
Kind: generated-test

```gherkin
Given a graph with customer (id bigint pk, email string(320) unique) and orders (id bigint pk, customer_id bigint fk not nullable, amount decimal(10,2)) and edge fk_orders_customer many_to_one optional false
When export(graph, "mermaid") is called
Then the output is "erDiagram\n  customer {\n    bigint id PK\n    string_320 email UK\n  }\n  orders {\n    bigint id PK\n    bigint customer_id FK\n    decimal_10_2 amount\n  }\n  customer ||--o{ orders : \"fk_orders_customer\"\n"

Given the same graph with edge fk_orders_customer set to each of: many_to_one optional true; one_to_one optional true; one_to_one optional false
When export(graph, "mermaid") is called for each
Then the last line of each output is, in order, "  customer |o--o{ orders : \"fk_orders_customer\"", "  customer |o--o| orders : \"fk_orders_customer\"" and "  customer ||--o| orders : \"fk_orders_customer\""
And export(graph, "plantuml") with the edge many_to_one optional true contains "customer |o..o{ orders"
```
