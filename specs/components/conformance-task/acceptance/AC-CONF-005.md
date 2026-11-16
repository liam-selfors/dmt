# AC-CONF-005

Covers: R-CONF-003
Kind: generated-test

```gherkin
Given a minimal project "shop" whose postgres profile uses VAR-DMT-TEST-POSTGRES-DSN (skipped when unset)
When main(["conformance", "--project-dir", dir]) runs
Then it returns 0, the orphan check passes because postgres rejects the insert, and no scratch schema remains
```
