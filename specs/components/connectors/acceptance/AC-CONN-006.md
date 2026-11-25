# AC-CONN-006

Covers: R-CONN-006
Kind: generated-test

```gherkin
Given dmt-logging configured json at level debug to a buffer and a duckdb connection
When query("SELECT 42") and execute("BROKEN") run
Then the buffer holds a sql.run event with adapter "duckdb", sql "SELECT 42" and an integer duration_ms, and a debug sql.error event whose sql is "BROKEN"
And with dmt-logging configured at level info instead, execute("BROKEN") still raises QueryError and leaves the buffer empty
```
