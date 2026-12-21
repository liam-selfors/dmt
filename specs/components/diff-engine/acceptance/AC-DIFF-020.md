# AC-DIFF-020

Covers: R-DIFF-006 R-DIFF-008
Kind: generated-test

```gherkin
Given a dialect whose capabilities have constraint_names false and drop_constraint false, desired checks ck_t "id > 0" and ck_n "(id > 0)" in that order with modes test and native, and a catalog holding one check "(id > 0)"
When diff is called
Then there is no change
Given the same dialect, desired unique keys uq_t [id] and uq_n [id] in that order with modes test and native, and a catalog holding one unique key [id]
When diff is called
Then there is no change
```
