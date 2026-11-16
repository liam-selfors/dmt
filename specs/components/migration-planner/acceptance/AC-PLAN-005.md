# AC-PLAN-005

Covers: R-PLAN-005
Kind: generated-test

```gherkin
Given a BaseDialect subclass named "lake" whose capabilities set alter_type false, a catalog holding core.t with column amount decimal(10,2), and a manifest widening it to decimal(12,2)
When plan is called
Then the plan has one change rebuild_table for core.t classified destructive, its steps are the dialect rebuild_table statements, and warnings mentions core.t and "alter_column_type not supported on lake"
```
