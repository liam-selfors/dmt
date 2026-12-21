# AC-DTASK-022

Covers: R-DTASK-005
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, `name` string).

```gherkin
Given that project applied once, then row (2, 'b@x', NULL) inserted into main.customer, then name changed to nullable: false
When main(["apply", "--project-dir", dir, "--preflight"]) runs
Then it returns 2, stderr contains "Apply refused: existing rows violate constraints the plan would enforce", main.customer.name is still nullable in the database, and run_results.json has command apply, status refused and no results
And main(["plan", "--project-dir", dir, "--preflight", "--offline"]) returns 3 and stderr contains "--preflight needs a connection; it cannot be combined with --offline"
```
