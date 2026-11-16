# AC-DBX-002

Covers: R-DBX-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called on string(20), integer, float32, timestamp, timestamp_tz, json, struct<a:integer>, time, and logical_type on "INT", "TIMESTAMP", "STRUCT<a: BIGINT>", "VARCHAR(10)"
Then the results are STRING, INT, FLOAT, TIMESTAMP_NTZ, TIMESTAMP, VARIANT, STRUCT<a: INT>, UnsupportedOperation; integer, timestamp_tz, struct<a:bigint>, string
```
