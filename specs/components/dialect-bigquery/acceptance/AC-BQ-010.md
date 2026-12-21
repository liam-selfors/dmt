# AC-BQ-010

Covers: R-BQ-001
Kind: generated-test

`d` is `dialect()`.

```gherkin
Given d
When its capabilities are read and dialect("x") is called
Then d.capabilities has exactly: modes primary_key ["informational"], unique [], foreign_key ["informational"], check []; defaults primary_key informational, unique test, foreign_key informational, check test; inline and alter_add each primary_key true, unique false, foreign_key true, check false; fk_actions false, transactional_ddl false, indexes false, identity false, comments true, grants true, rename_column true, rename_table true, alter_type true, constraint_names false, drop_constraint true, index_blocks_alter false, not_valid false, max_identifier_length 300
And dialect("x") raises ValueError whose message contains 'x'
```
