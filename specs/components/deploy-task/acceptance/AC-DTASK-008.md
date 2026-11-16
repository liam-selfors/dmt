# AC-DTASK-008

Covers: R-DTASK-007
Kind: generated-test

```gherkin
Given an applied duckdb project with a stale lock row for "shop/dev"
When main(["unlock", "--project-dir", dir]) runs
Then it returns 0 and prints "Released 1 lock(s)"
```
