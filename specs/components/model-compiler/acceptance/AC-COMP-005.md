# AC-COMP-005

Covers: R-COMP-005
Kind: generated-test

```gherkin
Given a template "audit" with columns created_at timestamp and updated_at timestamp, an entity using templates ["audit"] with own column id, and a second entity with own column created_at using the same template
When compile_documents runs
Then the first entity columns are id, created_at, updated_at in order; the second gets E218
```
