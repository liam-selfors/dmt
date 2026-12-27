# AC-DIFF-039

Covers: R-DIFF-017
Kind: generated-test

```gherkin
Given BaseDialect with constraint_names true, every mode native, previous None, and catalog table core.t with the columns id and x (integer), the primary key pk_t [id], the unique keys UQ_X [x] and uq_x [x], in that order, and the checks CK_X "x > 0" and ck_x "x > 1", in that order
When diff is called with a desired core.t that has the same columns and primary key, the unique key uq_x [x] and the check ck_x "x > 1"
Then the changes are exactly two drop_constraint, one of kind unique with detail name "UQ_X" and one of kind check with detail name "CK_X"
```
