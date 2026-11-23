# AC-VINT-003

Covers: R-VINT-001
Kind: generated-test

```gherkin
Given nodes a (schema core, tags [x], change null), b (schema sales, tags [y], change "added"), c (schema core, tags [y], subject_area "s")
When applyFilters is called with {schemas: ["core"]}, {schemas: ["core"], tags: ["y"]}, {changedOnly: true}, {subjectAreas: ["s"]} and {}
Then the results are ["a", "c"], ["c"], ["b"], ["c"] and ["a", "b", "c"]

When filtersFrom([["schemas", "core"], ["changedOnly", "1"], ["bogus", "x"], ["tags", "y"], ["schemas", "erp"]]) and filtersFrom([]) are called
Then they return {schemas: ["core", "erp"], tags: ["y"], subjectAreas: [], packages: [], changedOnly: true} and {schemas: [], tags: [], subjectAreas: [], packages: [], changedOnly: false}
```
