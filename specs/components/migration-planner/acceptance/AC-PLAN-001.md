# AC-PLAN-001

Covers: R-PLAN-001
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect (name ansi), a manifest whose entity u has physical {"ansi": {"x": 1}}, and the same dialect with strict True for an entity whose check has enforcement test
When plan is called for each
Then the duckdb plan raises PlanError with a message starting "entity.shop.u" mentioning "unknown physical option x", and the strict plan raises PlanError mentioning "strict_constraints"
```
