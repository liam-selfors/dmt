# AC-DTASK-026

Covers: R-DTASK-005
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key), whose plan is [1] create schema main and [2] create table main.customer.

DuckDB plans no validations of its own, so the test replaces the `plan` attribute of the loaded `migration_planner` module with a function that calls the original and, when the resulting plan has steps, appends three copies of its last step with these fields replaced: `phase` "validate", `kind` "validate_constraint", `classification` "safe", and
- `index` 3, `sql` "SELECT 1", `description` "validate check ck_a on main.customer"
- `index` 4, `sql` "SELECT * FROM no_such_table", `description` "validate check ck_b on main.customer"
- `index` 5, `sql` "SELECT 2", `description` "validate check ck_c on main.customer"

```gherkin
Given that project and that replaced plan function
When main(["apply", "--project-dir", dir]) runs
Then it returns 1; stdout has the lines "[3] success validate check ck_a on main.customer", "[4] error validate check ck_b on main.customer", "[5] success validate check ck_c on main.customer" and "Apply partly complete: 1 of 3 constraint validation(s) failed; those constraints are in place but existing rows were not checked"
And stdout contains none of "Apply failed", "Apply complete", "Converged" and "did not converge"
And run_results.json has status partial and 5 results, and the table main.customer exists
```
