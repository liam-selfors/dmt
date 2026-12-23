# `Manifest`

```json
{"metadata": {"dmt_schema_version": 1, "dmt_version": "<dmt_version()>",
              "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "…"},
 "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
 "defaults": {"enforcement": "auto", "strict_constraints": false},
 "nodes": {"entity.shop.orders": {"…": "a Node"}}}
```

`Manifest` has one more field, last: `api`, a mapping of plain JSON
values (`api-types`' `api_to_dict`) or `null`, the default. The key
`api` is in the JSON only when it is not `null`, after `nodes`.

`nodes` maps unique id to `Node`. A catalog uses the same shape with
`project_name` `null`.
