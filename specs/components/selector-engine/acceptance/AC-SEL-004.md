# AC-SEL-004

Covers: R-SEL-004
Kind: generated-test

```gherkin
Given the same chain
When select is called with select ["orders+"] and exclude ["payment"], and with select None and exclude ["+orders"]
Then the results are [line, orders] and [line, payment]
```
