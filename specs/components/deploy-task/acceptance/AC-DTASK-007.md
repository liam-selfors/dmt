# AC-DTASK-007

Covers: R-DTASK-006
Kind: generated-test

```gherkin
Given an applied duckdb project where orders references customer (duckdb resolves the foreign key to test) and a row in orders whose customer_id has no customer row
When main(["test", "--project-dir", dir]) runs
Then it returns 1, prints a FAIL line for foreign_key__orders__fk_orders_customer with "(1 violating rows)", and run_results.json has command test and status fail
```
