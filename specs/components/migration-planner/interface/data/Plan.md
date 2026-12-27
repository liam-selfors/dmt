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
                         "message": "create table core.customer"}],
            "can_be_refused": false}],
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
the catalog foreign key drops before a drop or rebuild, the foreign keys
R-PLAN-004 adds, R-PLAN-010's index drops
and re-creations, R-PLAN-013's validations) have `[]`. `read_plan` gives `[]` to a step without
`reasons` (a plan.json written by an older dmt).

`can_be_refused` says whether a row that already exists can make the step
fail (R-PLAN-024, D20). The class says what a step can do to the data, and
this says whether the data can stop the step, so a CI gate can hold back
`safe` steps that rows might refuse. It is the last field of `PlanStep`
and defaults to `False`, which `read_plan` also gives to a step without it.

A step that renders one diff change has that change's `kind`,
`classification`, `unique_id` and `relation_key`, and its `message` as
`description`. The steps the planner adds (R-PLAN-017) have these, `<new>` being the
relation key of the desired node and `<old>` that of the catalog node
(the same unless the plan renames the table):

| Step | `kind` | `classification` | `unique_id` | `relation_key` | `description` |
| --- | --- | --- | --- | --- | --- |
| extension created (R-PLAN-019) | `create_extension` | additive | null | null | `create extension <name>[ in schema <schema>]` |
| schema of a created table | `create_schema` | additive | null | `<schema>`, or `<database>.<schema>` when the node has a database | `create schema <relation_key>` |
| foreign key added after its table is created (R-PLAN-004) | `add_constraint` | additive | the entity's | `<new>` | `add foreign_key <name> on <new>` |
| catalog foreign key dropped before a drop or rebuild | `drop_constraint` | safe | the change's | `<old>` | `drop foreign_key <name> on <old>` |
| index dropped by R-PLAN-010 | `drop_index` | safe | the entity's | `<old>` | `drop index <name> on <old>` |
| index re-created by R-PLAN-010 | `add_index` | safe | the entity's | `<new>` | `create index <name> on <new>` |
| validation of R-PLAN-013 | `validate_constraint` | safe | the entity's | `<new>` | `validate <kind> <name> on <new>` |

`summary` counts changes, not statements: the `group_steps` groups of
`steps` per classification, every group counted, `create_schema` included.
`enforcement` is every planned entity's resolved modes, whether or not it
has steps: every entity of the manifest, or with `select` only the
selected ones.

Phases, in execution order: `create_extension` (PostgreSQL only), `create_schema`, `drop_constraint`,
`rename`, `create_table`, `alter_column`, `rebuild`, `add_constraint`,
`index`, `metadata` (comments, grants, revokes), `drop`, `validate`
(checks and foreign keys added `NOT VALID`, validated after the rest of
the plan commits; see `deploy-executor`). Validations come in the order
of their entities' first `add_constraint` step, then by constraint name.
`unmanaged` is the diff's `ChangeSet.unmanaged` plus the catalog tables
whose names clash by case, sorted, and `warnings` begin
with the diff's warnings.

`StepGroup` (returned by `group_steps`, never serialized), fields in this
order: `first` (int), `last` (int), `label` (str, `[<first>]` or
`[<first>-<last>]`), `kind`, `classification`, `unique_id`, `description`,
`steps` (the run's steps, as given).
