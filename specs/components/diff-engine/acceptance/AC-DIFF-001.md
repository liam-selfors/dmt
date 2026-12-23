# AC-DIFF-001

Covers: R-DIFF-001
Kind: generated-test

```gherkin
Given a manifest with entities core.customer (renamed_from client) and core.orders, and a catalog with core.client and nothing else, using the duckdb-like fake dialect whose hooks are identities and whose capabilities are its own copy (the test changes nothing on BaseDialect or on the Capabilities object BaseDialect instances share)
When diff is called
Then the changes are rename_table for core.customer with detail {"from": "client", "to": "customer"} and create_table for core.orders, and no column changes for customer when its columns equal client's
```
