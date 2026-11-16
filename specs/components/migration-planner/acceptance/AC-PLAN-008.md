# AC-PLAN-008

Covers: R-PLAN-008
Kind: generated-test

```gherkin
Given a plan written with write_plan to <tmp>/target
When read_plan(<tmp>/target/plan.json) is called, and on a missing path, and on a plan.json whose dmt_schema_version is 9
Then the first equals the original plan, plan.sql exists, and the other two raise PlanError
```
