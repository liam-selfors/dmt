# AC-ITASK-013

Covers: R-ITASK-008
Kind: generated-test

```gherkin
Given a project "shop" whose profile is a postgres output with dsn DMT_TEST_POSTGRES_DSN and a fresh schema (the test is skipped when that variable is unset), holding tables created as "Orders", orders and customer, each with an id bigint primary key
When main(["import", "warehouse", "--project-dir", dir, "--schema", <schema>, "--out", "models"]) runs
Then it returns 0, writes a model file for customer and none for either orders table, and stderr has a line starting "warning: tables " that names "Orders" and orders and ends "so neither was imported"
```
