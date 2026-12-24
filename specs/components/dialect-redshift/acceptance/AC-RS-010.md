# AC-RS-010

Covers: R-RS-007
Kind: generated-test

```gherkin
Given the dialect constructed with quoting off
When fold_identifier is called with "Customer", "customer" and "Order_Items"
Then it returns "customer", "customer" and "order_items", and quoted().fold_identifier("Customer") is "customer"
```
