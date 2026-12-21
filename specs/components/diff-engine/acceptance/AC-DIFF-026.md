# AC-DIFF-026

Covers: R-DIFF-016
Kind: generated-test

```gherkin
Given a dialect whose capabilities have constraint_names true, indexes true and max_identifier_length 10, and an entity t with column amount and
  the desired check ck_t_amount_positive "amount > 0" and the desired index ix_t_amount_first [amount], and a catalog holding check CK_T_AMOUN "(amount > 0)" and index ix_t_amoun [amount], with previous equal to the manifest
And the same, but with the manifest's check "amount >= 0" (previous still "amount > 0") and the manifest's index over [amount, other], a second column of t in both manifest and catalog
And the first again with max_identifier_length 63
When diff is called with each
Then the first gives no changes
And the second gives drop_constraint named CK_T_AMOUN, add_constraint named ck_t_amount_positive, drop_index named ix_t_amoun and add_index named ix_t_amount_first, and no other changes
And the third gives those same four kinds of change, because the full names differ within 63 characters
```
