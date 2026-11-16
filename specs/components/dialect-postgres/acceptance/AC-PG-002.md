# AC-PG-002

Covers: R-PG-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called with "binary(16)", "json", "timestamp_tz", "array<string(5)>", "array<array<integer>>", "struct<a:integer>"
Then the results are BYTEA, JSONB, TIMESTAMPTZ, VARCHAR(5)[], INTEGER[][], and the last raises UnsupportedOperation
```
