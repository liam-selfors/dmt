# AC-DTASK-013

Covers: R-DTASK-005
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb file target and entities customer and orders (orders references customer) where orders has check ck_bad "customer_id > no_such_fn(1)"
When main(["apply", "--project-dir", dir]) runs
Then it returns 1, prints a line that starts with "[" and ends with "] error create table main.orders", whose label contains <i>, and a line starting "Apply failed at step <i>: " followed by a message containing "no_such_fn", where <i> is the index of the one result in run_results.json whose status is error and whose sql starts with "CREATE TABLE main.orders", and run_results.json has command apply, status error and elapsed_seconds between 0 and 600
```
