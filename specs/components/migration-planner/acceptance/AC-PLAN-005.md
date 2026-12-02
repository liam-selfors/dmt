# AC-PLAN-005

Covers: R-PLAN-005
Kind: generated-test

```gherkin
Given a BaseDialect subclass named "lake" whose capabilities set alter_type false, a catalog holding core.t with column amount decimal(10,2), and a manifest widening it to decimal(12,2)
When plan is called
Then the plan has one change rebuild_table for core.t classified destructive, its steps are the dialect rebuild_table statements, and warnings mentions core.t and "alter_column_type not supported on lake"; every step has reasons exactly one dict, with kind "alter_column_type", column "amount" and detail {"from_type": "DECIMAL(10,2)", "to_type": "DECIMAL(12,2)", "change": "widening"}, and description "rebuild core.t: alter_column_type not supported on lake (" + that dict's message + ")"; and write_plan then read_plan returns steps whose reasons equal these
```
