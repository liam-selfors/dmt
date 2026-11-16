# AC-DCORE-007

Covers: R-DCORE-007
Kind: generated-test

```gherkin
Given a BaseDialect subclass whose capabilities set indexes false, comments false, rename_column false and alter_add.foreign_key false
When create_index, comment_table, rename_column and add_constraint for a foreign key are called
Then the first two return [] and the last two raise UnsupportedOperation
```
