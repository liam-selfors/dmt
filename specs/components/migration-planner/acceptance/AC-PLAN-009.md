# AC-PLAN-009

Covers: R-PLAN-009
Kind: generated-test

```gherkin
Given a plan for project shop on target dev (duckdb) with one additive step "CREATE SCHEMA IF NOT EXISTS core" described "create schema core", and an empty plan
When render_sql is called on each
Then the first is "-- dmt plan for shop on dev (duckdb)\n-- 1 additive, 0 safe, 0 destructive\n\n-- [1] additive: create schema core\nCREATE SCHEMA IF NOT EXISTS core;\n" and the second ends with "-- no changes\n"

Given a plan for shop on dev (duckdb) with steps 1 and 2 destructive rebuild_table steps of entity.shop.t, both described "rebuild core.t: x", with SQL "CREATE TABLE a (id INTEGER)" and "DROP TABLE t", then step 3 a safe drop_constraint step described "drop check c on core.u: (a > 0)" with SQL "ALTER TABLE core.u DROP CONSTRAINT c"
When render_sql is called
Then it is "-- dmt plan for shop on dev (duckdb)\n-- 0 additive, 1 safe, 1 destructive\n\n-- [1-2] destructive: rebuild core.t: x\nCREATE TABLE a (id INTEGER);\nDROP TABLE t;\n\n-- [3] safe: drop check c on core.u: (a > 0)\nALTER TABLE core.u DROP CONSTRAINT c;\n"
```
