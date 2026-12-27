# AC-PLAN-048

Covers: R-PLAN-016
Kind: generated-test

```gherkin
Given Lake as in AC-PLAN-042 (constraint_names false, drop_constraint raising UnsupportedOperation), a catalog holding core.t with columns id integer and kind string and the checks t_kind_check "(kind IN ('a', 'b'))" and t_id_check "(id > 0)", and a manifest whose core.t has the same columns, kind accepted_values ["a", "b", "c"] and no other check
When plan is called
Then every step is a rebuild_table step classified destructive and has_destructive is true, because the rebuild also drops t_id_check, which the widened check doesn't replace
When the manifest also has the check "id > 0"
Then every step is a rebuild_table step classified safe
```
