# AC-ITASK-010

Covers: R-ITASK-001
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile, and the `catalog_introspector` module already in sys.modules (loaded from gen/catalog-introspector) with its introspect monkeypatched to raise connectors' QueryError("SELECT 1", "boom")
When main(["import", "warehouse", "--schema", "main", "--out", "models/imported", "--project-dir", dir, "--profiles-dir", dir]) runs
Then it returns 1 without raising, stderr contains "error: " and "boom", and no models/imported directory exists
```
