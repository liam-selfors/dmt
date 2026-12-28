# R-PLAN-024

**R-PLAN-024** — Every step MUST have `can_be_refused` (D20): true when a row that already exists can make it fail, and false otherwise. It is true for exactly these steps:

- an `add_constraint` step that renders a change of the diff with `detail.mode` `native` and no `detail.widens`, unless it is rendered `NOT VALID` (R-PLAN-013);
- every `validate_constraint` step, the planner's own included;
- an `alter_column_nullable` step whose change has `detail.nullable` false;
- an `alter_column_type` step whose change has a `detail.change` other than `widening`;
- an `add_index` step, those of R-PLAN-010 included, for an index that is `unique` in the desired node, unless the catalog node has a unique index on the same set of columns, ignoring case;
- a `rebuild_table` step that isn't classified `safe` (R-PLAN-016), when one of the changes in its `reasons` is one of these: an `add_constraint`, `alter_column_nullable`, `alter_column_type` or `add_index` change that the points above name, or a `rebuild_table` change, since the diff then doesn't list what else differs. The copy checks every row, whatever `constraint_validation` says.

So a step on a table that the same plan creates always has false, the foreign keys of R-PLAN-004 included. `read_plan` MUST give false to a step without the key.
