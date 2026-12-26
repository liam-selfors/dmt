# AC-DIFF-036

Covers: R-DIFF-020
Kind: generated-test

```gherkin
Given a BaseDialect with constraint_names true, and catalog table core.t with column k (integer) and the checks ck_bad "k >>> 1 (((" and ck_good "k > 1", with no meta.unmodelled
When diff is called with a desired core.t that has only the column k, and previous None
Then the only change is drop_constraint ck_good, and unmanaged is ["check ck_bad on core.t"]
When previous's core.t (the same unique_id) has a check ck_bad
Then both checks give a drop_constraint
Given catalog table core.t with only the column c (string, default "'a\b' || 'c'", default_printed the same) and meta.unmodelled [{"kind": "default", "name": "c", "reason": "r"}]
When diff is called with a desired c that has no default, and previous None
Then there is no change, and unmanaged is ["default c on core.t"]
When the desired c has the default "'x'"
Then the only change is alter_column_default for c, and unmanaged is []
```
