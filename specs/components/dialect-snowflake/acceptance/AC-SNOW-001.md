# AC-SNOW-001

Covers: R-SNOW-001
Kind: generated-test

```gherkin
Given dialect()
When resolve_enforcement from dialect-core runs on a node with primary key pk_t, unique key uq_t_a, foreign key fk_t_p and check ck_t_1, all auto
Then the modes are informational, informational, informational, test; dialect("x") raises ValueError
```
