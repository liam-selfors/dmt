# AC-DCORE-022

Covers: R-DCORE-014
Kind: generated-test

```gherkin
Given rows for table core.t whose columns have column_default "  ('2020-01-01'::date + 1) ", "'a'::text" and null
When BaseDialect().build_catalog(rows) runs
Then the columns' default_printed are "('2020-01-01'::date + 1)", "'a'::text" and None, and their default is what normalize_default gives for each
```
