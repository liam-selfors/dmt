# AC-SEL-001

Covers: R-SEL-001
Kind: generated-test

```gherkin
Given a manifest with entities customer, orders (references customer), order_line (references orders) in package shop and source table erp.regions
When select is called with select None, with ["customer orders"], and with ["orders,tag:finance"] where only customer and orders have tag finance
Then the results are all four ids sorted, [entity.shop.customer, entity.shop.orders], and [entity.shop.orders]
```
