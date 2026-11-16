# AC-PG-009

Covers: R-PG-008
Kind: generated-test

```gherkin
Given dialect()
When normalize_default is called with "'x'::character varying", "(0)::numeric", "'-1.5'::numeric", "now()", "CURRENT_TIMESTAMP", "CURRENT_DATE", "true", None
Then the results are "'x'", "0", "-1.5", "current_timestamp", "current_timestamp", "current_date", "true", None
```
