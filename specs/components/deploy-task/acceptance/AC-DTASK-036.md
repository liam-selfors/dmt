# AC-DTASK-036

Covers: R-DTASK-021
Kind: generated-test

```gherkin
Given a minimal project "shop" with an empty models directory and a postgres profile (host 127.0.0.1, port 1, connect_retries 0, schema core), so that any connection would fail with exit code 4
When main runs ["plan", "--project-dir", dir], ["plan", "--project-dir", dir, "--offline"], ["plan", "--project-dir", dir, "--detailed-exitcode"] and ["apply", "--project-dir", dir]
Then each returns 1, its stderr contains the line "error: the project has no entities to plan. To start from an existing database, run dmt import warehouse --schema core --out models; otherwise add a model file", its stdout contains neither "dmt plan for" nor "No changes.", and the target directory has no plan.json, plan.sql or run_results.json
When models/customer.yml with the entity customer (id bigint primary key, enabled: false) is added
Then main(["plan", "--project-dir", dir]) gives the same line and returns 1
When enabled is removed
Then main(["plan", "--project-dir", dir, "--offline"]) returns 0
```
