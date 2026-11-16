# AC-ITEST-003

Covers: R-ITEST-003
Kind: generated-test

```gherkin
Given an in-memory DuckDB with core.customer(id) holding 1 and core.orders(id, customer_id) holding (1, 1), (2, 9), (3, 8), a test-mode foreign key orders.customer_id -> customer.id, a test-mode check "id > 0", and a test whose sql references a missing table
When run_tests runs with the BaseDialect, a duckdb connectors Connection (or any object with query) and sample_size 1
Then the foreign key result is fail with failures 2, one sample row and message "2 violating rows"; the check passes; the broken test is error with failures 0
```
