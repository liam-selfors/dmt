# AC-DUCK-003

Covers: R-DUCK-003
Kind: generated-test

```gherkin
Given an in-memory DuckDB with a table having one column per type string, string(20), char(3), smallint, integer, bigint, decimal(12,4), float32, float64, boolean, date, time, timestamp, timestamp_tz, binary, json, uuid, array<bigint>, struct<a:integer>
When the data_type of each column is read from information_schema.columns
Then normalize_physical of it equals normalize_physical(render_type(t)) for every column, and logical_type of it equals t with string lengths dropped and char(3) read as string
```
