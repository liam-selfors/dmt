# AC-PLAN-016

Covers: R-PLAN-012
Kind: generated-test

`Wary` is a `BaseDialect` subclass named "wary" whose only override is `add_constraint_warning(n, kind, k, m)` returning `"unchecked " + k.name` for kind `check` and `None` otherwise.

```gherkin
Given Wary(), a catalog holding core.t (column amount bigint) and a manifest giving core.t check ck_t_amount "amount >= 0" and unique key uq_t [amount], and creating core.u (column n bigint, check ck_u_n "n > 0")
When plan is called
Then warnings contains "unchecked ck_t_amount" exactly once and nothing mentioning ck_u_n or uq_t; and with the catalog check ck_t_amount "amount > 0" on core.t and previous= a manifest giving core.t check ck_t_amount "amount > 0", the steps for ck_t_amount are a drop_constraint then an add_constraint and warnings contains "unchecked ck_t_amount" exactly once
```
