# AC-CONN-004

Covers: R-CONN-004
Kind: generated-test

```gherkin
Given a duckdb connection
When query("SELECT 1 AS A, 'x' AS b") and execute("SELEC 1") run
Then the first returns [{"a": 1, "b": "x"}] and the second raises QueryError whose sql is "SELEC 1"
```
