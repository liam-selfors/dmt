# R-CONN-003

**R-CONN-003** — `execute` and `query` MUST translate each `?` placeholder outside quoted strings to the driver's parameter style (`?` for duckdb and pyodbc, `%s` for psycopg and redshift_connector, `%s` for snowflake's default `pyformat`, `:1`, `:2`… for oracledb, `@p0`, `@p1`… query parameters for BigQuery, `:p0`… for databricks) and bind `params` in order; with `params` `None` the SQL is sent unchanged.
