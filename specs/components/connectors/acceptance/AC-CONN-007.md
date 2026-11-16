# AC-CONN-007

Covers: R-CONN-007
Kind: generated-test

```gherkin
Given nothing
When driver_for is called with "snowflake", "fabric", "oracle" and "mysql"
Then the results are "snowflake-connector-python", "pyodbc", "oracledb", and ValueError
```
