# AC-DIFF-003

Covers: R-DIFF-003
Kind: generated-test

```gherkin
Given desired columns id, Email (renamed_from mail), note (not nullable, no default), status (not nullable, default "'new'") and catalog columns ID, mail, legacy
When diff is called
Then the changes are rename_column mail to Email, add_column note with requires_empty_table true, add_column status with requires_empty_table false, drop_column legacy (destructive), and nothing for id
```
