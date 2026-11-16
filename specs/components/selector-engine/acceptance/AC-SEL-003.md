# AC-SEL-003

Covers: R-SEL-003
Kind: generated-test

```gherkin
Given a chain line references orders references customer, and payment references orders
When select is called with ["+orders"], ["orders+"], ["1+line"], ["customer+1"] and ["@customer"]
Then the results are [customer, orders], [line, orders, payment], [line, orders], [customer, orders], and all four entities
```
