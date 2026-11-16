# AC-PG-004

Covers: R-PG-004
Kind: generated-test

```gherkin
Given dialect()
When logical_type is called with "character varying(20)", "text", "numeric(10,2)", "timestamp with time zone", "bytea", "integer[]"
Then the results are string(20), string, decimal(10,2), timestamp_tz, binary, array<integer>
```
