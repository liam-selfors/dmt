# AC-DTASK-020

Covers: R-DTASK-011
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, `name` string).

```gherkin
Given that project applied once, then rows (1, 'a@x', 'A'), (2, 'a@x', NULL) and (3, 'c@x', 'C') inserted into main.customer, then the model changed so that email has unique: true and name has nullable: false
When main(["plan", "--project-dir", dir, "--preflight"]) runs
Then it returns 1, stdout contains "Preflight: 1 existing rows violate name on main.customer", another line starting "Preflight: " and containing "existing rows violate" and "on main.customer" for the unique key on email, and a last Preflight line matching "Preflight: [0-9]+ constraint\(s\) checked, 2 violated"

Given the same project after the row with id 2 is deleted
When main(["plan", "--project-dir", dir, "--preflight"]) runs
Then it returns 0 and its last Preflight line ends ", 0 violated"

Given the original project (not yet applied) with the same model change
When main(["plan", "--project-dir", dir, "--preflight"]) runs
Then it returns 0 and prints "Preflight: 0 constraint(s) checked, 0 violated", because the table does not exist yet
```
