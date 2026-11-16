# R-ORA-002

**R-ORA-002** — `render_type`, `normalize_physical` and `logical_type` MUST follow `interface/data/OracleMapping.md`; for `string`, `string(20)`, `char(3)`, `smallint`, `integer`, `bigint`, `decimal(12,2)`, `float32`, `float64`, `boolean`, `date`, `timestamp`, `timestamp_tz`, `binary` and `binary(16)`, `logical_type(normalize_physical(render_type(t)))` MUST be `t`.
