# AC-ERDG-002

Covers: R-ERDG-002
Kind: generated-test

```gherkin
Given that manifest and a plan dict with steps create_table for entity.shop.orders, add_column for entity.shop.customer, drop_table with relation_key "core.old" and enforcement {"entity.shop.orders": {"fk_orders_customer": "test"}}
When build_graph is called with plan
Then orders change is added, customer changed, a node "dropped:core.old" with name "old" and change dropped exists, and the orders edge mode is "test"
```
