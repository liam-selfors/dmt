# R-DUCK-004

**R-DUCK-004** — `logical_type` MUST map normalized text: `VARCHAR` → `string`, `BLOB` → `binary`, `DOUBLE` → `float64`, `FLOAT` → `float32`, `TIMESTAMP WITH TIME ZONE` → `timestamp_tz`, `<T>[]` → `array<...>`, `STRUCT(a T, ...)` → `struct<a:...>` (field names unquoted, keeping their case: `STRUCT("Order" VARCHAR)` → `struct<Order:string>`), `HUGEINT` → `decimal(38,0)`, `UBIGINT` → `decimal(20,0)`, `UINTEGER` → `bigint`, `USMALLINT` → `integer`, `UTINYINT`/`TINYINT` → `smallint`, otherwise the base.
