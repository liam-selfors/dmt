# R-DUCK-010

**R-DUCK-010** — Every statement this dialect renders MUST parse with `sqlglot.parse_one(sql, read="duckdb")` and execute on DuckDB, except statements for operations the capabilities declare unsupported, which MUST NOT be rendered (`[]`) or MUST raise `UnsupportedOperation` per `dialect-core`.
