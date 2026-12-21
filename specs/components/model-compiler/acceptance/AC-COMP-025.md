# AC-COMP-025

Covers: R-COMP-005
Kind: generated-test

```gherkin
Given a source table with columns [{name: a, type: integer}, {name: A, type: string}]
When compile_project runs
Then it is not ok and the diagnostics hold exactly one E202, whose node is the source table's unique id
```
