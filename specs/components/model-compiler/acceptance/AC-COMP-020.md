# AC-COMP-020

Covers: R-COMP-003 R-COMP-006 R-COMP-008 R-COMP-018
Kind: generated-test

```gherkin
Given a source table with columns [a int] and primary_key [zz], and a second source table with columns [a int] and unique_keys [{columns: [yy]}]
When compile_project runs
Then the diagnostics hold one E211 naming zz and one E211 naming yy, and no other error
Given a source table with no columns and primary_key [zz]
When compile_project runs
Then it is ok and the source node's primary key columns are ["zz"]
Given a dmt_project.yml with models {"shop": {"legacy": {"+enabled": 0}}} and an entity in models/legacy/ and another in models/
When compile_project runs
Then the manifest holds only the entity in models/
Given an entity with columns [{name: a, type: int}, {name: A, type: integr}]
When compile_project runs
Then the diagnostics hold an E202 for the repeated name and an E205 for the type "integr"
Given an entity t with column Email string, an unnamed unique key on [EMAIL] and an unnamed index on [email]
When compile_project runs
Then the unique key is named "uq_t_Email" and the index "ix_t_Email"
```
