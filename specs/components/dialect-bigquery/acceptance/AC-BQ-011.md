# AC-BQ-011

Covers: R-BQ-002
Kind: generated-test

`d` is `dialect()`.

```gherkin
Given d
When render_type and logical_type are called on the inputs below
Then render_type gives string STRING, string(20) STRING(20), char(3) STRING(3), smallint INT64, bigint INT64, float32 FLOAT64, float64 FLOAT64, boolean BOOL, date DATE, time TIME, binary BYTES, binary(16) BYTES(16), json JSON, geography GEOGRAPHY
And logical_type gives INT64 bigint, FLOAT64 float64, BOOL boolean, NUMERIC decimal(38,9), STRING string, STRING(20) string(20), DATETIME timestamp, TIMESTAMP timestamp_tz, BYTES binary, BYTES(16) binary(16)
```
