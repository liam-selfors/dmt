# AC-DTASK-023

Covers: R-DTASK-013
Kind: generated-test

The project: a minimal project "shop" with a duckdb file target (schema `main`) and entities `customer` (`id` bigint primary key, `email` string nullable: false) and `orders` (`id` bigint primary key, `customer_id` bigint referencing ref('customer')), applied once. Its file fixtures/f.yml holds `version: 1` and fixtures: `one_customer` (insert customer [{id: 1, email: a@x}], expect accepted); `orphan` (setup [one_customer], insert orders [{id: 1, customer_id: 99}], expect caught); `dup_customer` (setup [one_customer], insert customer [{id: 1, email: b@x}], expect rejected); `no_customer` (insert orders [{id: 2, customer_id: null}], expect caught).

```gherkin
Given that project
When main(["test", "--project-dir", dir, "--fixtures"]) runs
Then it returns 1; stdout has "PASS one_customer (accepted)", a line starting "PASS orphan (caught by ", a line starting "PASS dup_customer (rejected: ", "FAIL no_customer: accepted and not caught" and "Fixtures: 3 passed, 1 failed, 0 errored"; run_results.json has command test, status fail and 4 results; and both tables are still empty

Given that project without the no_customer fixture
When the same command runs
Then it returns 0 and prints "Fixtures: 3 passed, 0 failed, 0 errored"

Given that project with fixtures/bad.yml holding "version: 1" and fixtures [{name: x, insert: {nowhere: [{id: 1}]}, expect: caught}]
When the same command runs
Then it returns 1 and stderr contains "fixtures/bad.yml: x: unknown entity nowhere"

Given that project without its fixtures directory
When the same command runs
Then it returns 0 and prints "No fixtures found."
```
