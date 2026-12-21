# `Manifest`

```json
{"metadata": {"dmt_schema_version": 1, "dmt_version": "<dmt_version()>",
              "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "…"},
 "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
 "defaults": {"enforcement": "auto", "strict_constraints": false},
 "nodes": {"entity.shop.orders": {"…": "a Node"}}}
```

`nodes` maps unique id to `Node`. A catalog uses the same shape with
`project_name` `null`.
