# AC-DUCK-007

Covers: R-DUCK-008
Kind: generated-test

```gherkin
Given dialect()
When validate_physical is called with {} and {"cluster_by": ["a"]}
Then the results are [] and ["unknown physical option cluster_by"]
```
