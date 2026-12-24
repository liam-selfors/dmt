# AC-COMP-030

Covers: R-COMP-002
Kind: generated-test

```gherkin
Given model file models/a.yml declaring entity customer at line 3 and model file models/b.yml declaring entity Customer at line 5, both in package shop and the same schema
When compile_documents runs
Then there is exactly one E201, on models/b.yml line 5, whose message is "duplicate entity entity.shop.Customer, first declared in models/a.yml:3"
```
