# `DbtLineage`

A dataclass with `project_name` and two lists of dicts:

```json
{"project_name": "analytics",
 "sources": [{"unique_id": "source.analytics.core.customer", "name": "customer",
              "source_name": "core", "relation_key": "dw.core.customer"}],
 "models": [{"unique_id": "model.analytics.stg_customer", "name": "stg_customer",
             "relation_key": "dw.analytics.stg_customer", "materialized": "view",
             "depends_on": ["source.analytics.core.customer"]}]}
```

`relation_key` is `<database>.<schema>.<identifier or name>` lower-cased,
the database part omitted when null — the same form as `manifest-types`'
`relation_key`. `depends_on` is the node's `depends_on.nodes`.
