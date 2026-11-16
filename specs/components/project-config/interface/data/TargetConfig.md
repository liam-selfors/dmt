# `TargetConfig`

A dataclass, fields in this order:

```json
{"profile_name": "shop", "target_name": "dev", "type": "duckdb",
 "schema": "main", "database": null, "threads": 4,
 "credentials": {"path": "dev.duckdb"}}
```

`credentials` holds every key of the output mapping except `type`,
`schema` and `threads`. `database` is the output's `database` key, else
its `project` (BigQuery), else its `catalog` (Databricks), else its
`dbname` (Postgres, Redshift), else `null`.
