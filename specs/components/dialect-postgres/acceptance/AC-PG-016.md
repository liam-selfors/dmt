# AC-PG-016

Covers: R-PG-012
Kind: generated-test

```gherkin
Given the dialect constructed with quoting off
When fold_identifier is called with "Customer", "customer" and "Order_Items"
Then it returns "customer", "customer" and "order_items", and quoted().fold_identifier("Customer") is "customer"
```
