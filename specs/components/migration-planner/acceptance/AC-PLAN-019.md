# AC-PLAN-019

Covers: R-PLAN-013
Kind: generated-test

The catalog and manifest are AC-PLAN-018's.

```gherkin
Given BaseDialect (not_valid false) and that manifest with defaults constraint_validation "deferred"
When plan is called
Then no step contains "NOT VALID", no step is in phase validate, and warnings contains "constraint_validation: deferred is not supported on ansi; constraints are checked when they are added" exactly once

Given Nv() with that manifest (defaults constraint_validation "immediate") and a catalog whose core.orders node also has fk_orders_customer and ck_orders_1 and meta.unvalidated_constraints ["fk_orders_customer"]
When plan is called
Then the plan has exactly two steps, in order: the add_constraint step for uq_orders_amount, then a step in phase validate with kind validate_constraint and sql "ALTER TABLE core.orders VALIDATE CONSTRAINT fk_orders_customer"
```
