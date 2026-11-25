# AC-DIFF-013

Covers: R-DIFF-007
Kind: generated-test

```gherkin
Given entity t with column status (accepted_values ["a", "b"]) and no checks, modes giving ck_t_status_values mode native, and the real dialect-core accepted_value_checks rendering "status IN ('a', 'b')"
And a dialect with constraint_names true whose catalog holds check ck_t_status_values "(status IN ('a', 'b'))", with previous equal to the manifest
And a dialect with constraint_names false whose catalog holds check "t_status_check" "(status IN ('a', 'b'))"
And a dialect with constraint_names true whose catalog holds ck_t_status_values "(status IN ('a'))" and whose previous has status accepted_values ["a"]
When diff is called with each
Then the first and second give no check changes
And the third gives drop_constraint ck_t_status_values then add_constraint ck_t_status_values
And with an empty catalog check list the first dialect gives exactly one add_constraint, for ck_t_status_values
```
