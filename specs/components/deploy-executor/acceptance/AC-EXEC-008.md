# AC-EXEC-008

Covers: R-EXEC-008
Kind: generated-test

```gherkin
Given dmt-logging configured json to a buffer and a successful two-step apply
When apply runs
Then the buffer has apply.step.start and apply.step.done events with index 1 and 2
```
