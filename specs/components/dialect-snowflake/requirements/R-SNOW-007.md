# R-SNOW-007

**R-SNOW-007** — Every DDL statement this dialect renders MUST parse with `sqlglot.parse_one(sql, read="snowflake")` without raising; introspection queries are exempt.
