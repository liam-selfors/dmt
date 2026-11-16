# AC-DIFF-012

Covers: R-DIFF-012
Kind: generated-test

```gherkin
Given a diff producing create_table for core.b, add_column z and drop_column a for core.a, and add_constraint for core.a
When diff is called
Then the changes are ordered: core.a add_column, core.a drop_column, core.a add_constraint, core.b create_table, and each message contains its relation key
```
