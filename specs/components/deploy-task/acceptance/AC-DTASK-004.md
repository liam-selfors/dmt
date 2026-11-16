# AC-DTASK-004

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given that project
When main(["apply", "--project-dir", dir]) runs and then main(["plan", "--project-dir", dir])
Then apply returns 0, prints "Apply complete", writes run_results.json with command apply and status success, both tables exist in the database, and the second plan prints "No changes."
```
