# AC-BQ-002

Covers: R-BQ-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called on integer, decimal(10,2), decimal(40,10), decimal(20,12), timestamp, timestamp_tz, uuid, array<string(5)>, struct<a:integer,b:boolean>
Then the results are INT64, NUMERIC(10,2), BIGNUMERIC(40,10), BIGNUMERIC(20,12), DATETIME, TIMESTAMP, STRING(36), ARRAY<STRING(5)>, STRUCT<a INT64, b BOOL>; and logical_type(normalize_physical("NUMERIC(10, 2)")) is decimal(10,2)
```
