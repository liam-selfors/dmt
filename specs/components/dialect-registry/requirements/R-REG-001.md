# R-REG-001

**R-REG-001** — `get_dialect(t)` MUST load (per the glossary's "Dependency loading", only when called) and return the result of the `dialect(variant, quoting=quoting, repo_root=repo_root)` function of: `dialect-postgres` for `postgres`, `dialect-duckdb` for `duckdb`, `dialect-snowflake` for `snowflake`, `dialect-bigquery` for `bigquery`, `dialect-redshift` for `redshift`, `dialect-databricks` for `databricks`, `dialect-oracle` for `oracle` (all with `variant` `None`), and `dialect-tsql` for `sqlserver`, `synapse` and `fabric` with `variant` equal to the adapter type.
