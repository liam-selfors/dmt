# R-DUCK-002

**R-DUCK-002** — `render_type` MUST override the base for: `char(n)` → `VARCHAR(n)`; `float32` → `FLOAT`; `float64` → `DOUBLE`; `binary`/`binary(n)` → `BLOB`; `timestamp_tz` → `TIMESTAMPTZ`; `array<T>` → `render_type(T)` + `[]`; `struct<a:T,...>` → `STRUCT(<quoted a> render_type(T), ...)`. `geography` MUST raise `UnsupportedOperation`.
