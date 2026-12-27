# AC-PLAN-042

Covers: R-PLAN-024
Kind: generated-test

`Nv` is a `BaseDialect` subclass whose capabilities equal the base's except `not_valid` true. `Dx` is one whose capabilities equal the base's except `index_blocks_alter` true. `Lake` is the dialect of testing.md. Every mode is native.

```gherkin
Given Nv(), a catalog holding core.t (column a integer, nullable), and a manifest with defaults constraint_validation "deferred" whose core.t also has the check ck_t_a "a > 0" and the unique key uq_t_a [a]
When plan is called
Then the add_constraint step of ck_t_a ends with " NOT VALID" and has can_be_refused false
And the add_constraint step of uq_t_a has can_be_refused true
And the validate_constraint step of ck_t_a has can_be_refused true

Given Lake(), a catalog holding core.t with the columns id integer and kind string and the check t_kind_check "(kind IN ('a', 'b'))", and a manifest whose core.t has the same columns and kind accepted_values ["a", "b", "c"]
When plan is called
Then every step is a rebuild_table step classified safe, with can_be_refused false

Given the same, but with kind accepted_values ["a", "c"]
When plan is called
Then every step is a rebuild_table step classified destructive, with can_be_refused true

Given Dx(), a catalog holding core.t with the nullable columns id integer and x integer and the unique index ux_t_x [x], and a manifest whose core.t has id not nullable, the same unique index, and the new unique index ux_t_id [id]
When plan is called
Then the alter_column_nullable step and the add_index step of ux_t_id have can_be_refused true
And the drop_index and add_index steps of ux_t_x have can_be_refused false
```
