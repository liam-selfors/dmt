# AC-COMP-015

Covers: R-COMP-015
Kind: generated-test

```gherkin
Given checks "amount >= 0 and status in ('a', 'b')" on an entity with amount and status, "amout > 0", and "amount >>> 1 ((("
When compile_documents runs
Then the first is accepted, the second gives E211 naming amout, the third gives E216
```
