# AC-DTASK-018

Covers: R-DTASK-004
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, `name` string).

```gherkin
Given that project applied once with main(["apply", "--project-dir", dir])
When main(["plan", "--project-dir", dir, "--detailed-exitcode"]) runs; then after a nullable column note (string) is added to customer; then after a column referencing ref('missing_entity') is added instead
Then the first returns 0 and prints "No changes.", the second returns 2 and prints "Plan: ", and the third returns 1
And main(["plan", "--project-dir", dir]) on the second state returns 0
```
