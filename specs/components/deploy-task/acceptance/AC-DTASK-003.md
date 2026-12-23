# AC-DTASK-003

Covers: R-DTASK-004
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer and orders (orders references customer)
When main(["plan", "--project-dir", dir]) runs
Then it returns 0, stderr is empty (a compile that succeeds prints no diagnostics summary), target/plan.json and target/plan.sql exist, stdout contains "CREATE TABLE" for customer before orders and "Plan: " with "to add"; and with a reference to ref("missing_entity") added it returns 1
```
