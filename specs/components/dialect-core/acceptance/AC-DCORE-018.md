# AC-DCORE-018

Covers: R-DCORE-011
Kind: generated-test

```gherkin
Given rows for the table main.t with columns a_b, c, a, b_c and r; checks rows t_a_check "a > 0", t_a_check "a < 9" and t_a_check "a <> 5"; key_constraints rows, all named t_a_b_c_key and UNIQUE, with constraint_id 6 for a_b (ordinal 1) and c (2) and constraint_id 7 for a (1) and b_c (2), in the order a_b, a, c, b_c; and foreign_keys rows, both named t_r_id_fkey, on r (ordinal 1), with constraint_id 10 to main.p.id and 11 to main.q.id
When BaseDialect().build_catalog is called
Then table.main.t has three checks, all named t_a_check, with those expressions in that order; two unique keys named t_a_b_c_key, with columns [a_b, c] and [a, b_c]; and two foreign keys named t_r_id_fkey, to table.main.p and table.main.q
And with the constraint_id left out of rows for one unique key on [a_b, c], there is one unique key with those two columns
```
