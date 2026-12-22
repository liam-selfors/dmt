# AC-DTASK-027

Covers: R-DTASK-015
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file holding entity `customer` (`id` bigint primary key).

```gherkin
Given that project applied once, then row (1) inserted into main.customer, then the columns email (string) and age (integer), both nullable: false without a default, and note (string, nullable) added to the entity, and target/plan.json deleted
When main(["plan", "--project-dir", dir]) runs
Then it returns 1, stderr contains "Cannot add main.customer.age: the table has rows, and the column is not nullable and has no default. Give it a default, or add it as nullable, fill it, and then set nullable: false." and then the same line for email (plan order: changes are sorted by column name, R-DIFF-012), and none for note, stdout does not contain "ALTER TABLE", and target/plan.json does not exist
And main(["apply", "--project-dir", dir]) returns 2 with the same two lines on stderr, main.customer still has only the column id, and run_results.json has command apply, status refused and no results
And main(["plan", "--project-dir", dir, "--offline"]) returns 0
And after the row is deleted, main(["apply", "--project-dir", dir]) returns 0 and main.customer has the four columns
```
