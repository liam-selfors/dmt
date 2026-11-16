# AC-CONF-003

Covers: R-CONF-005
Kind: generated-test

```gherkin
Given a minimal project "shop" whose duckdb profile points at a temp file database
When main(["conformance", "--project-dir", dir]) runs
Then it returns 0, prints PASS for deploy, introspect, idempotent, valid_rows, orphan, integrity_tests and cleanup and "Conformance: 7/7 checks passed on duckdb", and the database has no dmt_conformance_ schema afterwards
```
