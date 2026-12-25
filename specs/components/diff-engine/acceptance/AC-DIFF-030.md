# AC-DIFF-030

Covers: R-DIFF-017
Kind: generated-test

```gherkin
Given a BaseDialect and catalog table core.t with columns "Email" string and email integer, and desired table core.t with columns Email string and email integer
When diff is called
Then there is no change to either column
```
