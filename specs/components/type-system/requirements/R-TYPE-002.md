# R-TYPE-002

**R-TYPE-002** — `parse_type` MUST accept these aliases and return the
  canonical type shown: `varchar`/`text`/`nvarchar` → `string` (with a
  length when one is given, e.g. `varchar(20)` → `string(20)`);
  `nchar(n)` → `char(n)`; `int`/`int4`/`int32` → `integer`;
  `int2`/`int16` → `smallint`; `int8`/`int64`/`long` → `bigint`;
  `numeric`/`number` → `decimal` (same parameter rules);
  `float`/`double`/`float8` → `float64`; `real`/`float4` → `float32`;
  `bool` → `boolean`; `datetime`/`timestamp_ntz` → `timestamp`;
  `timestamptz`/`timestamp_ltz` → `timestamp_tz`;
  `bytes`/`varbinary`/`blob` → `binary` (with a length when given);
  `variant`/`jsonb` → `json`.
