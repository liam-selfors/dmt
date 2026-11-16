# R-DBX-006

**R-DBX-006** — Every DDL statement this dialect renders MUST parse with `sqlglot.parse_one(sql, read="databricks")` without raising.
