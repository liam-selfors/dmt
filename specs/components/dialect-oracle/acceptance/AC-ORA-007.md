# AC-ORA-007

Covers: R-ORA-006
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with "'x' \n", "SYSDATE", "systimestamp ", "CURRENT_TIMESTAMP", "1" and None
Then the results are "'x'", "current_date", "current_timestamp", "current_timestamp", "1" and None
```
