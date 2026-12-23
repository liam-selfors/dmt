# AC-DIFF-024

Covers: R-DIFF-015
Kind: generated-test

The dialect is BaseDialect with constraint_names false; entity core.t has columns kind (string) and lvl (integer), every constraint has mode native, and the catalog node core.t has the same columns.

```gherkin
Given kind has accepted_values ["b", "a", "it's"], lvl has accepted_values [1, 2, 3], and the catalog holds checks t_kind_check "(kind IN ('a', 'it''s'))" and t_lvl_check "(lvl IN (1, 2))"
When diff is called
Then the add_constraint for ck_t_kind_values has detail.widens "t_kind_check", the one for ck_t_lvl_values has detail.widens "t_lvl_check", and both dropped checks still produce their drop_constraint, whose detail has no key widens
```
