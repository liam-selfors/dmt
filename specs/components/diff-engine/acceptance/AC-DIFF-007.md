# AC-DIFF-007

Covers: R-DIFF-007
Kind: generated-test

```gherkin
Given a dialect with constraint_names true, desired check ck_t_1 "amount >= 0", previous holding ck_t_1 "amount > 0" and the catalog holding ck_t_1 "(amount > 0)"; and a dialect with constraint_names false whose catalog holds check "t_amount_check" "(amount >= 0)"
When diff is called with each
Then the first gives drop_constraint ck_t_1 then add_constraint ck_t_1; the second gives no check changes
```
