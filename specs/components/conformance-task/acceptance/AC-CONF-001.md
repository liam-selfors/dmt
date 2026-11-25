# AC-CONF-001

Covers: R-CONF-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile
When main runs ["conformance", "--project-dir", dir, "--keep=x"], ["conformance", "--bogus"], ["conformance", "--project-dir", dir, "--kee"], ["--project-dir", dir], ["plan", "--project-dir", dir] and []
Then each returns 3 and prints a usage message to stderr
```
