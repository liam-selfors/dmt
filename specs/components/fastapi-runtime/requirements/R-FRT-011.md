# R-FRT-011

**R-FRT-011** — `Runtime` MUST raise `ConfigurationError` for a URL of another database than PostgreSQL or DuckDB, naming its kind but no other part of the URL; for a `lock_timeout` that is not above zero; and for a `time_zone` that `zoneinfo` does not know. A URL that starts `postgresql://` or `postgres://` MUST be opened with psycopg 3. Creating a Runtime MUST NOT connect to the database. `ctx.now()` MUST raise `ValueError` when the clock returns a naive time.
