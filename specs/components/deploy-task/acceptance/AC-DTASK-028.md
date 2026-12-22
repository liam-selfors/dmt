# AC-DTASK-028

Covers: R-DTASK-015
Kind: generated-test

The project: as in AC-DTASK-027.

```gherkin
Given that project applied once, then row (1) inserted into main.customer, then the entity renamed to client with renamed_from customer and the column email (string, nullable: false, no default) added
When main(["plan", "--project-dir", dir]) runs
Then it returns 2, stderr contains "error E501: Cannot add main.client.email: the table has rows", and the refusal in target/plan.json has relation_key "main.client" and column "email"
And with default "'none'" on email, main(["apply", "--project-dir", dir]) returns 0 and the row of main.client is (1, 'none')
And, starting again from the project applied once with row (1) in main.customer, with the primary key moved from id (kept, nullable: false) to a new column code (string, nullable: false, no default) and the column email (string, nullable: false, no default) added, which duckdb plans as a rebuild of several statements, main(["plan", "--project-dir", dir]) returns 2, stderr has exactly one E501 line for main.customer.code and one for main.customer.email, and target/plan.json has exactly those two refusals
```
