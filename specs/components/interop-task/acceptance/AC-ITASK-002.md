# AC-ITASK-002

Covers: R-ITASK-002
Kind: generated-test

```gherkin
Given a minimal project "shop" whose duckdb profile points at a file database holding schema main with tables customer (id BIGINT PRIMARY KEY) and orders (id BIGINT PRIMARY KEY, customer_id BIGINT REFERENCES customer(id))
When main(["import", "warehouse", "--project-dir", dir, "--schema", "main", "--out", "models/imported"]) runs, then again, then with --overwrite
Then the first returns 0, writes models/imported/main/customer.yml and orders.yml and prints "Imported 2 table(s)"; the second returns 1 (files exist); the third returns 0; orders.yml gives its foreign key "enforcement": "native", because duckdb's default for foreign keys is test, and customer.yml has no "enforcement"
```
