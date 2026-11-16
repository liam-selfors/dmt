# AC-ERDX-002

Covers: R-ERDX-001
Kind: generated-test

```gherkin
Given the same graph with schema core and customer described "People's data"
When export is called with dbml, plantuml and dot, and mermaid with column_mode keys
Then dbml contains "Table core.customer {", "  id \"bigint\" [pk, not null]" and "Ref fk_orders_customer: core.orders.customer_id > core.customer.id"; plantuml starts with "@startuml" and contains "customer ||..|{ orders"; dot starts with "digraph erd {" and contains "-> \"entity.shop.customer\""; the keys-mode mermaid has no amount line
```
