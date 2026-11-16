# AC-DOCS-004

Covers: R-DOCS-004
Kind: generated-test

```gherkin
Given a manifest with orders (pk_orders, fk_orders_customer -> customer, ck_orders_1) and a plan dict with enforcement {"entity.shop.orders": {"pk_orders": "native", "fk_orders_customer": "test", "ck_orders_1": "native"}} and one step
When generate is called with the plan
Then index.html contains #tab-changes, the embedded plan, and constraint rows for pk_orders, fk_orders_customer (target customer, mode test) and ck_orders_1
```
