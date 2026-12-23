# AC-PLAN-020

Covers: R-PLAN-014
Kind: generated-test

```gherkin
Given the postgres dialect, an entity orders in schema core with renamed_from was_orders and physical {"postgres": {"fillfactor": 70}}, the same entity without physical options as previous, and a catalog holding core.was_orders with the same columns and no core.orders
When plan is called
Then one statement renames core.was_orders to orders, and it comes before every statement of the rebuild
And the rebuild's INSERT selects from core.orders and its DROP TABLE drops core.orders
And no statement after the rename mentions was_orders
```
