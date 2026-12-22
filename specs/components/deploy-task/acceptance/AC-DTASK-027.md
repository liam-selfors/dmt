# AC-DTASK-027

Covers: R-DTASK-015
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and one model file, models/customer.yml, holding entity `customer` (`id` bigint primary key).

```gherkin
Given that project applied once, then row (1) inserted into main.customer, then the columns email (string) and age (integer), both nullable: false without a default, and note (string, nullable) added to the entity, and target/plan.json and target/plan.sql deleted, then an empty target/plan.sql written
When main(["plan", "--project-dir", dir]) runs
Then it returns 2, stderr contains "models/customer.yml: error E501: Cannot add main.customer.age: the table has rows, and the column is not nullable and has no default. Give it a default, or add it as nullable, fill it, and then set nullable: false." and then the same line for email (plan order: changes are sorted by column name, R-DIFF-012), and none for note, stdout does not contain "ALTER TABLE", target/plan.sql does not exist, and target/plan.json is JSON with metadata, project_name "shop", no "steps" key, and refusals equal to [{"code": "E501", "relation_key": "main.customer", "column": "age", "path": "models/customer.yml", "message": <the age message>}, {the same for email}]
And main(["plan", "--project-dir", dir, "--detailed-exitcode"]) returns 2 with the same refusals in target/plan.json
And main(["apply", "--project-dir", dir, "--plan", "target/plan.json"]) returns 2 with the same two lines on stderr and main.customer still has only the column id
And main(["apply", "--project-dir", dir]) returns 2 with the same two lines on stderr, main.customer still has only the column id, and run_results.json has command apply, status refused and no results
And main(["plan", "--project-dir", dir, "--offline"]) returns 0
And after the row is deleted, main(["apply", "--project-dir", dir]) returns 0 and main.customer has the four columns
```
