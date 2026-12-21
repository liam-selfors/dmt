# AC-SNOW-009

Covers: R-SNOW-001
Kind: generated-test

```gherkin
Given dialect()
When its capabilities are read
Then they have exactly: modes primary_key, unique and foreign_key ["informational"], check ["native"]; defaults primary_key, unique and foreign_key informational, check test; inline and alter_add each primary_key true, unique true, foreign_key true, check true; fk_actions false, transactional_ddl false, indexes false, identity true, comments true, grants true, rename_column true, rename_table true, alter_type true, constraint_names true, drop_constraint true, index_blocks_alter false, not_valid false, max_identifier_length 255
```
