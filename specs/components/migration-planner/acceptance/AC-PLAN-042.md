# AC-PLAN-042

Covers: R-PLAN-024
Kind: generated-test

`Nv` is a `BaseDialect` subclass whose capabilities equal the base's except `not_valid` true; `Lake` one whose capabilities have `constraint_names` false and whose `drop_constraint` method raises `UnsupportedOperation("drop_constraint is not supported on lake")`; `Dx` one whose capabilities equal the base's except `index_blocks_alter` true. Every mode is native.

```gherkin
Given Nv(), a catalog holding core.t (column a integer, nullable), and a manifest with defaults constraint_validation "deferred" whose core.t has the check ck_t_a "a > 0" and the unique key uq_t_a [a] too
When plan is called
Then can_be_refused is false for the add_constraint step of ck_t_a, which ends with " NOT VALID", and true for that of uq_t_a and for the validate_constraint step of ck_t_a
Given Lake(), a catalog holding core.t with the columns id integer and kind string and the check t_kind_check "(kind IN ('a', 'b'))", and a manifest whose core.t has the same columns and kind accepted_values ["a", "b", "c"]
When plan is called
Then every step is a rebuild_table step classified safe, with can_be_refused false
When the accepted_values are ["a", "c"] instead
Then every step is a rebuild_table step classified destructive, with can_be_refused true
Given Dx(), a catalog holding core.t with the nullable columns id integer and x integer and the unique index ux_t_x [x], and a manifest whose core.t has id not nullable, the same unique index, and the new unique index ux_t_id [id]
When plan is called
Then can_be_refused is true for the alter_column_nullable step and the add_index step of ux_t_id, and false for the drop_index and add_index steps of ux_t_x
```
