# AC-DTASK-028

Covers: R-DTASK-015
Kind: generated-test

The project: as in AC-DTASK-027.

```gherkin
Given that project applied once, then row (1) inserted into main.customer, then the entity renamed to client with renamed_from customer and the column email (string, nullable: false, no default) added
When main(["plan", "--project-dir", dir]) runs
Then it returns 2, stderr contains "error E501: Cannot add main.client.email: the table has rows", and the refusal in target/plan.json has relation_key "main.client" and column "email"
And with default "'none'" on email, main(["apply", "--project-dir", dir]) returns 0 and the row of main.client is (1, 'none')
```
