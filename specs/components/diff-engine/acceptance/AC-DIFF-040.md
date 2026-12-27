# AC-DIFF-040

Covers: R-DIFF-007
Kind: generated-test

The texts are compared by R-DIFF-007's text normalization, since none of them parses.

```gherkin
Given BaseDialect with constraint_names true, mode native, and a catalog table core.t with the column k (integer) and the check ck_k, previous holding core.t (the same unique_id) with the check ck_k, the catalog's ck_k having the same expression as previous's, and sqlglot unable to parse any of the expressions below
When diff is called with previous ck_k "\"K\" !!! 1" and desired ck_k "(k  !!!  1)"
Then there is no change
When diff is called with previous ck_k "k !!! '\"a\"'" and desired ck_k "k !!! 'a'"
Then the changes are a drop_constraint and an add_constraint for ck_k
When diff is called with previous ck_k "(k !!! 1x" and desired ck_k "k !!! 1"
Then the changes are a drop_constraint and an add_constraint for ck_k
```
