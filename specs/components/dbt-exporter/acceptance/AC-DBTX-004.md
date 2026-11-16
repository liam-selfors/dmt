# AC-DBTX-004

Covers: R-DBTX-004
Kind: generated-test

```gherkin
Given any manifest with two schemas
When export is called twice
Then every file loads with yaml.safe_load and both results are equal
```
