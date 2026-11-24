# `Plan` and `PlanStep`

Dataclasses, fields in this order; `plan.json` is `plan_to_dict`:

```json
{"metadata": {"dmt_schema_version": 1, "...": "manifest-types new_metadata()"},
 "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
 "steps": [{"index": 1, "phase": "create_table", "kind": "create_table",
            "classification": "additive", "unique_id": "entity.shop.customer",
            "relation_key": "core.customer", "sql": "CREATE TABLE ...",
            "description": "create table core.customer"}],
 "summary": {"additive": 1, "safe": 0, "destructive": 0},
 "has_destructive": false,
 "enforcement": {"entity.shop.customer": {"pk_customer": "native"}},
 "warnings": [], "unmanaged": []}
```

`summary` counts the diff's planned changes (not statements, and not the planner's own `create_schema` steps) per classification.
`enforcement` is every planned entity's resolved modes, whether or not it
has steps.

Phases, in execution order: `create_schema`, `drop_constraint`,
`rename`, `create_table`, `alter_column`, `rebuild`, `add_constraint`,
`index`, `metadata` (comments, grants, revokes), `drop`.
