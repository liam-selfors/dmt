# AC-VINT-003

Covers: R-VINT-001
Kind: generated-test

```gherkin
Given nodes a (schema core, tags [x], change null), b (schema sales, tags [y], change "added"), c (schema core, tags [y], subject_area "s")
When applyFilters is called with {schemas: ["core"]}, {schemas: ["core"], tags: ["y"]}, {changedOnly: true} and {}
Then the results are ["a", "c"], ["c"], ["b"] and ["a", "b", "c"]
```
