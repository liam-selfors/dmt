# R-DUCK-003

**R-DUCK-003** — `normalize_physical` MUST, after the base normalization, drop the length of `VARCHAR(n)`, and map `TIMESTAMPTZ` → `TIMESTAMP WITH TIME ZONE`, `FLOAT4`/`REAL` → `FLOAT`, `FLOAT8` → `DOUBLE`, `INT`/`INT4` → `INTEGER`, `INT8` → `BIGINT`, `INT2` → `SMALLINT`, `BOOL` → `BOOLEAN`, `BYTEA` → `BLOB`, `NUMERIC` → `DECIMAL`, so that for every type `t` `render_type` supports, `normalize_physical(render_type(t))` equals `normalize_physical` of the `data_type` DuckDB reports in `information_schema.columns` for a column created with `render_type(t)`.
