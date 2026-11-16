# AC-COMP-016

Covers: R-COMP-016
Kind: generated-test

```gherkin
Given column defaults 0, -1.5, "'it''s'", "CURRENT_TIMESTAMP", "true", "now()" and a string column with identity true
When compile_documents runs
Then the first five are accepted, "now()" gives E215, and the identity column gives E213
```
