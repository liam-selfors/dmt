# AC-DIFF-042

Covers: R-DIFF-003
Kind: generated-test

```gherkin
Given BaseDialect, previous None, and catalog table core.t with the columns id, a and b (each integer)
When diff is called with a desired core.t whose columns are id and b (integer) with renamed_from "a"
Then there is no rename_column, and the only change is drop_column a
```
