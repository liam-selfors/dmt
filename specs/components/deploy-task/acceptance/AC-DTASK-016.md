# AC-DTASK-016

Covers: R-DTASK-001
Kind: generated-test

```gherkin
Given the duckdb project of AC-DTASK-003, with the `catalog_introspector` module already in sys.modules (loaded from gen/catalog-introspector) and its introspect monkeypatched to raise connectors' QueryError("SELECT 1", "boom")
When main(["plan", "--project-dir", dir, "--profiles-dir", dir]) runs
Then it returns 1 without raising, stderr contains "error: " and "boom", and stdout has no "Plan: " line
```
