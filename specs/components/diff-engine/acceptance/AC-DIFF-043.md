# AC-DIFF-043

Covers: R-DIFF-020
Kind: generated-test

The dialect is the duckdb-named fake dialect with `constraint_names` false. Entity `t` in schema `core` has the columns `a` and `b` integer; every mode is native. The expressions `a >=> 0`, `a >=> 1` and `b >=> 2` don't parse.

```gherkin
Given a desired and previous core.t whose only check is ck_t_1 "a >=> 0", and a catalog core.t whose only check is t_a_check "(a >=> 1)"
When diff is called
Then the changes are drop_constraint t_a_check and add_constraint ck_t_1, unmanaged is [] and there are no warnings

Given a desired and previous core.t whose only check is ck_t_1 "a >=> 0", and a catalog core.t with the checks t_a_check "(a >=> 0)" and t_b_check "(b >=> 2)"
When diff is called
Then there are no changes, unmanaged is ["check t_b_check on core.t"] and there are no warnings

Given a desired and previous core.t whose only check is ck_t_1 "a >=> 0", and a catalog core.t with the checks t_a_check "(a >=> 1)" and t_b_check "(b >=> 2)"
When diff is called
Then the only change is add_constraint ck_t_1, unmanaged is ["check t_a_check on core.t", "check t_b_check on core.t"], and warnings is exactly ["checks t_a_check, t_b_check on core.t don't parse, and dmt can't tell which of them it deployed; the plan leaves them, so an old check may still be enforced"]
```
