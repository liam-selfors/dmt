# AC-SNOW-010

Covers: R-SNOW-004
Kind: generated-test

```gherkin
Given dialect()
When validate_physical is called with {"transient": true, "change_tracking": false, "rely_constraints": true}, then with each of {"transient": "yes"}, {"change_tracking": 1} and {"rely_constraints": "no"}
Then the first gives [] and each of the others gives exactly one message, which names its option
```
