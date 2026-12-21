# `Plan`, `PlanStep` and `StepGroup`

Dataclasses, fields in this order; `plan.json` is `plan_to_dict`:

```json
{"metadata": {"dmt_schema_version": 1, "...": "manifest-types new_metadata()"},
 "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
 "steps": [{"index": 1, "phase": "create_table", "kind": "create_table",
            "classification": "additive", "unique_id": "entity.shop.customer",
            "relation_key": "core.customer", "sql": "CREATE TABLE ...",
            "description": "create table core.customer",
            "reasons": [{"kind": "create_table", "column": null, "constraint": null,
                         "constraint_kind": null, "detail": {},
                         "message": "create table core.customer"}]}],
 "summary": {"additive": 1, "safe": 0, "destructive": 0},
 "has_destructive": false,
 "enforcement": {"entity.shop.customer": {"pk_customer": "native"}},
 "warnings": [], "unmanaged": []}
```

A step's `reasons` are the diff changes it renders, each as the dict of
its `diff-engine` `Change` fields `kind`, `column`, `constraint`,
`constraint_kind`, `detail` and `message` (in that order): the one change
a step renders, or for a planner rebuild (R-PLAN-005) every change the
rebuild replaced. Steps the planner adds on its own (`create_schema`,
the catalog foreign key drops before a rebuild, R-PLAN-010's index drops
and re-creations, R-PLAN-013's validations) have `[]`. `read_plan` gives `[]` to a step without
`reasons` (a plan.json written by an older dmt).

`summary` counts changes, not statements: the `group_steps` groups of
`steps` per classification, every group counted, `create_schema` included.
`enforcement` is every planned entity's resolved modes, whether or not it
has steps: every entity of the manifest, or with `select` only the
selected ones.

Phases, in execution order: `create_schema`, `drop_constraint`,
`rename`, `create_table`, `alter_column`, `rebuild`, `add_constraint`,
`index`, `metadata` (comments, grants, revokes), `drop`, `validate`
(checks and foreign keys added `NOT VALID`, validated after the rest of
the plan commits; see `deploy-executor`).

`StepGroup` (returned by `group_steps`, never serialized), fields in this
order: `first` (int), `last` (int), `label` (str, `[<first>]` or
`[<first>-<last>]`), `kind`, `classification`, `unique_id`, `description`,
`steps` (the run's steps, as given).
