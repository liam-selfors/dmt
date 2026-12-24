# AC-SNOW-015

Covers: R-SNOW-010
Kind: generated-test

```gherkin
Given the dialect constructed with quoting off
When fold_identifier is called with "Customer", "CUSTOMER" and "Order_Items"
Then it returns "CUSTOMER", "CUSTOMER" and "ORDER_ITEMS", and quoted().fold_identifier("Customer") is "CUSTOMER"
```
