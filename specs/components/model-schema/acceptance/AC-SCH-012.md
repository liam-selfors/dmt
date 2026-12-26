# AC-SCH-012

Covers: R-SCH-009
Kind: generated-test

```gherkin
Given a model file whose entity has unique_keys [{columns: [email], enforcement: test}] and whose source table has unique_keys [{name: uq_s, columns: [code], enforcement: informational}]
When validated with json_schema()
Then there are no issues, and enforcement: sometimes on the entity's unique key gives an issue at /entities/0/unique_keys/0/enforcement
```
