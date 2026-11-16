# AC-CONF-001

Covers: R-CONF-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile
When main runs ["conformance", "--project-dir", dir, "--keep=x"] and ["conformance", "--bogus"]
Then both return 3
```
