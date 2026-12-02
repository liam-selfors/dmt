# AC-ITASK-012

Covers: R-ITASK-007
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile and entities customer and orders (orders references customer), and main(["dbt", "export", "--project-dir", dir, "--out", "dbt"]) run once
When main(["dbt", "export", "--project-dir", dir, "--out", "dbt", "--check"]) runs
Then it returns 0, prints "dbt files are up to date", and no file under dbt changed

Given that export, then a column note (string) with description "A note" added to customer, and a file dbt/extra.yml created by hand
When the same --check command runs, and again with "--overwrite"
Then each returns 1, stdout holds a unified diff whose "---" line names the sources file of customer's schema and which has an added line containing "note", stderr contains that path followed by " is out of date" and "run dmt dbt export --overwrite to regenerate", stderr does not mention extra.yml, and no file under dbt changed
```
