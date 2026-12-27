# AC-DTASK-021

Covers: R-DTASK-012
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key, `email` string, `name` string).

```gherkin
Given that project applied once, then row (2, 'b@x', NULL) inserted into main.customer, then name changed to nullable: false
When main(["plan", "--project-dir", dir, "--preflight", "--sample-size", "1"]) runs
Then the line after "Preflight: 1 existing row violates name on main.customer" starts with two spaces and is JSON holding "id": 2 and "name": null, and the output ends with "Preflight: 1 constraint(s) checked, 1 violated" plus a newline
```
