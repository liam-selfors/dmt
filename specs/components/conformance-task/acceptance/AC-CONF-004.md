# AC-CONF-004

Covers: R-CONF-004
Kind: generated-test

```gherkin
Given the same project
When main(["conformance", "--project-dir", dir, "--keep"]) runs
Then it prints "kept schema dmt_conformance_" and that schema still holds cf_customer
```
