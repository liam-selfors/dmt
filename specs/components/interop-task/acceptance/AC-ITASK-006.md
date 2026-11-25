# AC-ITASK-006

Covers: R-ITASK-002
Kind: generated-test

```gherkin
Given a minimal project "shop" whose duckdb profile points at a file database holding main."Customer" ("Id" BIGINT, CONSTRAINT pk_cust PRIMARY KEY ("Id"))
When main(["import", "warehouse", "--project-dir", dir, "--schema", "main", "--out", "m1"]) runs, then with "--out", "m2", "--fold-case", "lower", "--no-constraint-names"; and on a project whose postgres target is 127.0.0.1 port 1 (connect_retries 0)
Then the first returns 0 and writes m1/main/Customer.yml with entity Customer and column Id; the second writes m2/main/customer.yml with entity customer and column id; the third returns 4 with a non-empty stderr
```
