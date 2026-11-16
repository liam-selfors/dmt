# AC-DUCK-002

Covers: R-DUCK-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called with "char(3)", "float32", "float64", "binary(16)", "timestamp_tz", "array<bigint>", "struct<a:integer,Order:string>", "geography"
Then the results are VARCHAR(3), FLOAT, DOUBLE, BLOB, TIMESTAMPTZ, BIGINT[], STRUCT(a INTEGER, "Order" VARCHAR), and geography raises UnsupportedOperation
```
