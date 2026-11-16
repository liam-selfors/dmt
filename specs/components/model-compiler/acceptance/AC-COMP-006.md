# AC-COMP-006

Covers: R-COMP-006
Kind: generated-test

```gherkin
Given an entity with columns typed "VARCHAR(20)", "number(10,2)" and "integr"
When compile_documents runs
Then the first two are stored as "string(20)" and "decimal(10,2)" and the third gives E205 at its type line
```
