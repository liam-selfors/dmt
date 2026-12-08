# AC-DCORE-015

Covers: R-DCORE-005
Kind: generated-test

```gherkin
Given BaseDialect() and node core.t with column amount bigint, check ck_t_amount "amount >= 0" and primary key pk_t [amount]
When add_constraint_warning is called with (t, "check", ck_t_amount, "native") and (t, "primary_key", pk_t, "informational")
Then both return None
```
