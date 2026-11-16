# AC-EXEC-007

Covers: R-EXEC-007
Kind: generated-test

```gherkin
Given two lock rows for "shop/dev" and one for "shop/prod"
When release_lock(..., "shop", "dev") is called
Then it returns 2 and only the prod row remains
```
