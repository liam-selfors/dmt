# AC-DIFF-025

Covers: R-DIFF-015
Kind: generated-test

The dialect is BaseDialect with constraint_names false; entity core.t has columns kind (string) and other (string), every constraint has mode native, and the catalog node core.t has the same columns and, in each case, one check named t_kind_check.

```gherkin
Given each of these pairs of the catalog's check and the entity's only declared check, ck_t_1:
  "(kind IN ('a', 'b'))" and "kind IN ('a')";
  "(kind IN ('a', 'b'))" and "kind IN ('a', 'c')";
  "(kind IN ('a'))" and "kind IN ('A', 'b')";
  "(kind IN ('a'))" and "other IN ('a', 'b')";
  "(kind NOT IN ('a'))" and "kind NOT IN ('a', 'b')";
  "(length(kind) > 1)" and "kind IN ('a', 'b')"
When diff is called with each
Then each gives a drop_constraint for t_kind_check and an add_constraint for ck_t_1 whose detail has no key widens
Given the catalog's check "(kind IN ('a'))", the entity's check "kind IN ('a', 'b')", and the catalog node's meta.unvalidated_constraints ["t_kind_check"]
When diff is called
Then the add_constraint for ck_t_1 has no key widens in its detail, and without that meta key it has detail.widens "t_kind_check"
```
