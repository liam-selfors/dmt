# AC-DIFF-005

Covers: R-DIFF-005
Kind: generated-test

```gherkin
Given a dialect with comments true and catalog column x (nullable true, default "'a'", description "") on a table described "T", and desired x (nullable false, default "'A'", description "X col") on an entity described "T2", and an identity mismatch on column y
When diff is called
Then the changes include alter_column_nullable (nullable false), alter_column_comment, alter_table_comment and no alter_column_default (defaults equal case-insensitively), and warnings contains "cannot change identity of core.t.y"
```
