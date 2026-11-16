# AC-COMP-017

Covers: R-COMP-017
Kind: generated-test

```gherkin
Given two entities in schema core each with an index named ix_shared, and two in different schemas with that index name
When compile_documents runs
Then the first pair gives one E217 and the second pair none
```
