# AC-MAN-006

Covers: R-MAN-006
Kind: generated-test

```gherkin
Given nothing
When new_metadata() is called twice
Then both have dmt_schema_version 1 and dmt_version "0.1.0a4", generated_at matches "^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$",
  the two invocation_id values are different valid UUID4 strings, and dmt_version() returns "0.1.0a4"
```
