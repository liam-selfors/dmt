# AC-TSQL-008

Covers: R-TSQL-007
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with "((0))", "(N'x')", "(getdate())", "((1))" and None
Then the results are "0", "'x'", "current_timestamp", "1" and None
```
