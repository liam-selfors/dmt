# R-DBX-002

**R-DBX-002** — `render_type`, `normalize_physical` and `logical_type` MUST follow `interface/data/DatabricksMapping.md`; for `string`, `smallint`, `integer`, `bigint`, `decimal(10,2)`, `float32`, `float64`, `boolean`, `date`, `timestamp`, `timestamp_tz`, `binary`, `json`, `array<bigint>` and `struct<a:bigint>`, `logical_type(normalize_physical(render_type(t)))` MUST be `t`.
