# AC-DIFF-008

Covers: R-DIFF-008
Kind: generated-test

```gherkin
Given desired foreign key fk_o_c with mode test and a catalog holding a matching foreign key "o_c_fkey", and a catalog unique key "stray" [code] not declared in the model
When diff is called
Then there are drop_constraint changes for "o_c_fkey" and "stray" and no add_constraint
```
