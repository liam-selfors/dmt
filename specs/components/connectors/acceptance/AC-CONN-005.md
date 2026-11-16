# AC-CONN-005

Covers: R-CONN-005
Kind: generated-test

```gherkin
Given a duckdb connection to a file database with table t (x integer)
When begin, execute("INSERT INTO t VALUES (1)"), rollback, then begin, execute("INSERT INTO t VALUES (2)"), commit, then execute("INSERT INTO t VALUES (3)") without begin
Then the table holds 2 and 3 after reconnecting
```
