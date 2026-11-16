# AC-PLAN-009

Covers: R-PLAN-009
Kind: generated-test

```gherkin
Given a plan for project shop on target dev (duckdb) with one additive step "CREATE SCHEMA IF NOT EXISTS core" described "create schema core", and an empty plan
When render_sql is called on each
Then the first is "-- dmt plan for shop on dev (duckdb)\n-- 1 additive, 0 safe, 0 destructive\n\n-- [1] additive: create schema core\nCREATE SCHEMA IF NOT EXISTS core;\n" and the second ends with "-- no changes\n"
```
