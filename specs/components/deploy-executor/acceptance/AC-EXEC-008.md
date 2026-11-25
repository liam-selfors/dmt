# AC-EXEC-008

Covers: R-EXEC-008
Kind: generated-test

```gherkin
Given dmt-logging configured json at level debug to a buffer and a successful two-step apply
When apply runs
Then the buffer has, for index 1 and then index 2, a debug apply.step.start event followed by an info apply.step.done event, each carrying the step's kind and its description as message
And when dmt-logging is configured at level info instead, a second apply on a fresh target leaves exactly two apply events in the buffer, both apply.step.done
```
