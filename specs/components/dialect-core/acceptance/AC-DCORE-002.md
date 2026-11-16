# AC-DCORE-002

Covers: R-DCORE-002
Kind: generated-test

```gherkin
Given a node with primary key pk_t, unique key uq_t_a, foreign key fk_t_p, check ck_t_1 and column status with accepted_values ["a", "b"]
When resolve_enforcement is called with the base Capabilities
Then modes has exactly pk_t, uq_t_a, fk_t_p, ck_t_1 and ck_t_status_values, and kinds maps them to primary_key, unique, foreign_key, check, check
```
