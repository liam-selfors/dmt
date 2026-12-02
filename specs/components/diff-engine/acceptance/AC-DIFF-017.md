# AC-DIFF-017

Covers: R-DIFF-013
Kind: generated-test

Entity `t` in schema `core` has columns `id` integer (primary key `pk_t`) and `hours` integer; mode native for every constraint; previous equal to the manifest unless stated.

```gherkin
Given a dialect with constraint_names false, desired check ck_t_hours "hours > 0 and hours <= 20", and a catalog t with primary key "t_pkey" on [id] and check "t_hours_check" "((hours > 0) AND (hours <= 24))"
When diff is called
Then the check changes are add_constraint with constraint ck_t_hours, detail {"mode": "native", "expression": "hours > 0 and hours <= 20"} and message "add check ck_t_hours on core.t: hours > 0 and hours <= 20", and drop_constraint with detail {"name": "t_hours_check", "expression": "((hours > 0) AND (hours <= 24))"} and message "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))"

Given a dialect with constraint_names true, desired check ck_t_hours "hours <= 20", previous check ck_t_hours "hours <= 24" and a catalog t with primary key pk_t on [id] and check ck_t_hours "(hours <= 24)"
When diff is called
Then the changes are drop_constraint with message "drop check ck_t_hours on core.t: (hours <= 24)" then add_constraint with message "add check ck_t_hours on core.t: hours <= 20"

Given a dialect with constraint_names true, an empty catalog entity t (columns id and hours, no constraints) and desired primary key pk_t
When diff is called
Then the add_constraint change for pk_t has message "add primary_key pk_t on core.t" and detail {"mode": "native"}
```
