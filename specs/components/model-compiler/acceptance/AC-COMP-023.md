# AC-COMP-023

Covers: R-COMP-006
Kind: generated-test

```gherkin
Given an entity with columns [{name: a, type: int}, {name: A, type: integr}]
When compile_project runs
Then the diagnostics hold an E202 for the repeated name and an E205 for the type "integr"
```
