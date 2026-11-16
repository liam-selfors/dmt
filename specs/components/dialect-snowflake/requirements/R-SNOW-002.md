# R-SNOW-002

**R-SNOW-002** — `render_type`, `normalize_physical` and `logical_type` MUST follow `interface/data/SnowflakeMapping.md` exactly; for every logical type `t`, `logical_type(normalize_physical(render_type(t)))` MUST be `t` when `t` is `string`, `string(n)`, `char(n)`, `bigint`, `decimal(p,s)`, `float64`, `boolean`, `date`, `time`, `timestamp`, `timestamp_tz`, `binary`, `json`, `geography`.
