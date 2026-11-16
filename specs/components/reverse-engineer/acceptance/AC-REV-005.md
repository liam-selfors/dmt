# AC-REV-005

Covers: R-REV-005
Kind: generated-test

```gherkin
Given tables core.orders and sales.orders
When to_model_files is called
Then it raises ReverseEngineerError mentioning core.orders and sales.orders
```
