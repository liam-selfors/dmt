# AC-COMP-024

Covers: R-COMP-008
Kind: generated-test

```gherkin
Given an entity t with column Email string, an unnamed unique key on [EMAIL] and an unnamed index on [email]
When compile_project runs
Then the unique key is named "uq_t_Email" and the index "ix_t_Email"
```
