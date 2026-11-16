# AC-PG-003

Covers: R-PG-003
Kind: generated-test

```gherkin
Given a live server at VAR-DMT-TEST-POSTGRES-DSN and a table created with one column per type string, string(20), char(3), smallint, integer, bigint, decimal(12,4), float32, float64, boolean, date, time, timestamp, timestamp_tz, binary, json, uuid, array<bigint>
When each column format_type text is read from pg_catalog
Then for every column normalize_physical(format_type text) equals normalize_physical(render_type(t)) and logical_type(format_type text) equals t
```
