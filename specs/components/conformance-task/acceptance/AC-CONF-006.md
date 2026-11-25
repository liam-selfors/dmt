# AC-CONF-006

Covers: R-CONF-003
Kind: generated-test

```gherkin
Given a minimal project "shop" whose duckdb profile (target "dev") points at a temp file database, and main(["conformance", "--project-dir", dir]) has run once so the dependency modules are loaded in sys.modules
When the loaded deploy_executor module's apply is monkeypatched to call the real apply and return its result with status "error" and the first step's status "error" and message "boom" (dataclasses.replace), and main runs again; and again with apply returning the real result with status "error" and every step left "success"
Then the first run returns 1 and prints "FAIL deploy: boom", "SKIP introspect", "SKIP idempotent", "SKIP valid_rows", "SKIP orphan", "SKIP integrity_tests", "PASS cleanup" and "Conformance: 1/7 checks passed on duckdb (dev)"; the second prints "FAIL deploy: apply status error"
```
