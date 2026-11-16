# AC-LOG-007

Covers: R-LOG-007
Kind: generated-test

```gherkin
Given configure(fmt="json", stream=buf)
When log is called twice, then reset() is called, configure(fmt="json", stream=buf2) and log called again
Then both first records carry the same invocation_id equal to invocation_id() before reset,
  it is a valid UUID4, and the record after reset carries a different one
```
