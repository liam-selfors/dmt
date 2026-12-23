# AC-PLAN-021

Covers: R-PLAN-015
Kind: generated-test

```gherkin
Given a dialect whose render_type raises UnsupportedOperation "no type time" for the logical type time, an empty catalog, and entities core.a and core.c with a column of type time and core.b without one
When plan is called
Then it raises PlanError whose messages are "core.a: no type time" and "core.c: no type time", in any order
```
