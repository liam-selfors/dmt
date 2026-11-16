# AC-REV-004

Covers: R-REV-004
Kind: generated-test

```gherkin
Given a catalog with table CORE.ORDERS (column ID)
When to_model_files is called with fold_case "lower" and "preserve"
Then the keys are "core/orders.yml" with names orders/id, and "CORE/ORDERS.yml" with ORDERS/ID
```
