# AC-DTASK-009

Covers: R-DTASK-003
Kind: generated-test

```gherkin
Given a duckdb project with entities customer, orders (references customer) and audit_log, applied once
When main(["plan", "--project-dir", dir, "-s", "audit_log"]) runs after changing a column of each
Then the plan steps concern only audit_log
```
