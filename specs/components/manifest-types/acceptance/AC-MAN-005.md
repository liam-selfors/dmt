# AC-MAN-005

Covers: R-MAN-005
Kind: generated-test

```gherkin
Given a Node with schema "Core" and name "Orders", and one with database "DW", schema "Core", name "Orders"
When relation_key is called on each
Then the results are "core.orders" and "dw.core.orders"
```
