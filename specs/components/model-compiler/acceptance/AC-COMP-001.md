# AC-COMP-001

Covers: R-COMP-001
Kind: generated-test

```gherkin
Given two documents, one with an entity whose column nullable is "yes" and a valid one with an entity "customer"
When compile_documents runs
Then the result is not ok, has one E102 diagnostic whose line is the nullable value line, and no diagnostic for the valid document
```
