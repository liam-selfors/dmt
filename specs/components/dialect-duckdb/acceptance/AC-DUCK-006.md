# AC-DUCK-006

Covers: R-DUCK-007
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with "CAST('x' AS VARCHAR)", "'x'", "0", "CAST(-1.5 AS DECIMAL(2,1))", "now()", "CURRENT_TIMESTAMP", "current_date", "true", None, "('a)b')", "(1)::INTEGER", "CAST((2) AS INTEGER)", "'x'::VARCHAR", "((0))", "'it''s'"
Then the results are "'x'", "'x'", "0", "-1.5", "current_timestamp", "current_timestamp", "current_date", "true", None, "'a)b'", "1", "2", "'x'", "0", "'it''s'"
```
