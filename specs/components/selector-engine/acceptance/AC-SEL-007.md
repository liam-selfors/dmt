# AC-SEL-007

Covers: R-SEL-006
Kind: generated-test

```gherkin
Given a manifest with entity customer
When select is called with ["tag:nothing customer"]
Then the result is [entity.shop.customer]
```
