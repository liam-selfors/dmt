# AC-ORA-011

Covers: R-ORA-009
Kind: generated-test

```gherkin
Given the dialect constructed with quoting off
When fold_identifier is called with "Customer", "CUSTOMER" and "Order_Items"
Then it returns "CUSTOMER", "CUSTOMER" and "ORDER_ITEMS", and quoted().fold_identifier("Customer") is "CUSTOMER"
```
