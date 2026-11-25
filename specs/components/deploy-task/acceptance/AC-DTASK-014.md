# AC-DTASK-014

Covers: R-DTASK-006
Kind: generated-test

```gherkin
Given the applied project of AC-DTASK-007 with its orphan orders row
When main(["test", "--project-dir", dir]), then with "--all", then with "-s", "customer" run
Then the first prints exactly one test line, the FAIL line, and "Tests: 0 passed, 1 failed, 0 errored", with run_results.json elapsed_seconds between 0 and 600; the second returns 1 and prints "Tests: 5 passed, 1 failed, 0 errored" with PASS lines for not_null__customer__customer_id and primary_key__orders__pk_orders; the third returns 0, prints "Tests: 0 passed, 0 failed, 0 errored" and run_results.json has status pass
```
