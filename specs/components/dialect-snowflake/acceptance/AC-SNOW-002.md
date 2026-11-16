# AC-SNOW-002

Covers: R-SNOW-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called on integer, decimal(10,2), float32, timestamp, json, uuid, array<integer>, struct<a:integer>; normalize_physical on "TEXT", "NUMBER", "TIMESTAMP_NTZ(9)", "DOUBLE"; and logical_type on "NUMBER(38,0)", "VARCHAR(16777216)", "TIMESTAMP_LTZ", "OBJECT"
Then the results are NUMBER(38,0), NUMBER(10,2), FLOAT, TIMESTAMP_NTZ, VARIANT, VARCHAR(36), ARRAY, OBJECT; VARCHAR(16777216), NUMBER(38,0), TIMESTAMP_NTZ, FLOAT; bigint, string, timestamp_tz, json; and the R-SNOW-002 round trip holds for each listed type
```
