# AC-ERDX-007

Covers: R-ERDX-001
Kind: generated-test

```gherkin
Given AC-ERDX-001's graph plus a node "entity.shop.legacy" named legacy in schema core with column id bigint pk and change "dropped", and an edge "entity.shop.orders|fk_orders_legacy" from orders to legacy
When export is called with mermaid
Then the output has no "legacy" anywhere and ends with "  customer ||--o{ orders : \"fk_orders_customer\"\n"

Given a graph with nodes a (columns k1 bigint pk, k2 bigint pk) and b (columns k1 bigint fk, k2 bigint fk) in schema core and edge fk_b_a from b to a with columns ["k1", "k2"] and referenced_columns ["k1", "k2"]
When export is called with dbml
Then the output contains "Ref fk_b_a: core.b.(k1, k2) > core.a.(k1, k2)"

Given AC-ERDX-002's graph (customer described "People's data")
When export is called with dot
Then the output contains "<tr><td><b>customer</b></td></tr><tr><td><i>People's data</i></td></tr><tr><td>id bigint</td></tr>"
```
