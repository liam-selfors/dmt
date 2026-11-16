# AC-CONN-003

Covers: R-CONN-003
Kind: generated-test

```gherkin
Given fake driver modules for oracledb, google.cloud.bigquery and databricks.sql that record the SQL and parameters they receive
When execute("INSERT INTO t VALUES (?, ?, 'a?b')", ["x", 2]) runs on each
Then oracledb receives "INSERT INTO t VALUES (:1, :2, 'a?b')" with ["x", 2], bigquery receives "@p0, @p1" placeholders with two query parameters, and databricks receives ":p0, :p1" with {"p0": "x", "p1": 2}
```
