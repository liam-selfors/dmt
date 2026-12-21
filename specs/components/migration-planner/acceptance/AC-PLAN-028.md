# AC-PLAN-028

Covers: R-PLAN-013
Kind: generated-test

The dialect is a BaseDialect subclass (not_valid false) whose add_constraint is overridden with exactly the signature (self, n, kind, k, m), without a not_valid parameter, and returns super().add_constraint(n, kind, k, m). The catalog holds core.t with columns id integer and parent_id integer.

```gherkin
Given each of the defaults {} and {"constraint_validation": "deferred"}, and a manifest whose core.t has the same columns, primary key pk_t [id], a check ck_t "id > 0" and a foreign key fk_t [parent_id] to itself [id]
When plan is called
Then it raises nothing, and the add_constraint steps are exactly those of pk_t, ck_t and fk_t, in that order
Given an empty catalog and that manifest
When plan is called
Then it raises nothing
```
