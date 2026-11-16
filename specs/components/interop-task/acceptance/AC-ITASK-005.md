# AC-ITASK-005

Covers: R-ITASK-005
Kind: generated-test

```gherkin
Given that project with schema main and a dbt manifest.json whose source main.customer feeds model stg_customer
When main(["dbt", "lineage", "--project-dir", dir, "--dbt-manifest", path]) runs
Then it returns 0 and prints "customer: 1 source(s), 1 model(s)" and an indented line with the stg_customer model id
```
