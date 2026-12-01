# AC-DIFF-016

Covers: R-DIFF-007
Kind: generated-test

Every case uses one entity `t` (columns `a`, `b`, `x` integer and `amount` decimal(12,2), no accepted values) whose only check (mode native) is the desired check named below, with previous equal to the manifest unless stated. "dialect D" is a dialect with `name` "duckdb" and constraint_names false; "dialect P" has `name` "postgres" and constraint_names true.

```gherkin
Given these cases
  | dialect | desired check                     | catalog check                                | previous check                     |
  | D       | ck_t_1 "a is null or a >= b"      | t_a_check "((a IS NULL) OR (a >= b))"        | same as desired                    |
  | D       | ck_t_1 "a <> 0 and b <= 24"       | t_a_check "((\"A\" != 0) AND (b <= 24))"     | same as desired                    |
  | D       | ck_t_1 "(a + b) * x > 0"          | t_a_check "((a + (b * x)) > 0)"              | same as desired                    |
  | D       | ck_t_1 "amount >=> 0"             | t_a_check "(AMOUNT >=> 0)"                   | same as desired                    |
  | D       | ck_t_1 "amount >=> 0"             | t_a_check "(amount >=> 1)"                   | same as desired                    |
  | P       | ck_t_1 "(a >= 0) AND (a <= 10)"   | ck_t_1 "((a >= 0) AND (a <= 10))"            | ck_t_1 "a >= 0 and a <= 10"        |
  | P       | ck_t_1 "a >= 0 and a <= 10"       | ck_t_1 "((a >= 0) AND (a < 10))"             | ck_t_1 "a >= 0 and a < 10"         |
When diff is called with each
Then cases 1, 2, 4 and 6 give no check changes
And cases 3 and 5 each give add_constraint ck_t_1 and drop_constraint t_a_check
And case 7 gives drop_constraint ck_t_1 then add_constraint ck_t_1
```
