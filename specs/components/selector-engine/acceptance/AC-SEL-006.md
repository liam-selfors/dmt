# AC-SEL-006

Covers: R-SEL-002
Kind: generated-test

```gherkin
Given a previous manifest with customer and orders and a current manifest where orders changed and refund is new
When select is called with ["state:modified"] and with ["state:new"], passing previous
Then the results are [orders, refund] and [refund]
```
