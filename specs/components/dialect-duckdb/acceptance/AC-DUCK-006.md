# AC-DUCK-006

Covers: R-DUCK-007
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with "CAST('x' AS VARCHAR)", "'x'", "0", "CAST(-1.5 AS DECIMAL(2,1))", "now()", "CURRENT_TIMESTAMP", "current_date", "true", None
Then the results are "'x'", "'x'", "0", "-1.5", "current_timestamp", "current_timestamp", "current_date", "true", None
```
