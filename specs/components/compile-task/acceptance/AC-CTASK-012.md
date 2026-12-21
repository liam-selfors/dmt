# AC-CTASK-012

Covers: R-CTASK-002 R-CTASK-007 R-CTASK-008 R-CTASK-009
Kind: generated-test

```gherkin
Given a minimal project "shop" with a duckdb profile whose one entity orders references ref("missing_entity")
When main(["ls", "--project-dir", dir, "--profiles-dir", dir, "--output", "json"]) and main(["lint", "--project-dir", dir, "--profiles-dir", dir]) run
Then each returns 1, its stdout is empty, and its stderr contains "missing_entity" and "1 error(s)"
Given a minimal project "shop" with no target/ and no dmt_packages/ directory
When main(["clean", "--project-dir", dir]) runs
Then it returns 0, its stdout is empty, and dir holds no target directory
```
