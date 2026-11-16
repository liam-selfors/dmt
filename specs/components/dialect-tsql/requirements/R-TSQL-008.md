# R-TSQL-008

**R-TSQL-008** — Every statement this dialect renders MUST parse with `sqlglot.parse_one(sql, read="tsql")` without raising, except synapse and fabric `CREATE TABLE` statements containing `NOT ENFORCED`, which sqlglot cannot parse.
