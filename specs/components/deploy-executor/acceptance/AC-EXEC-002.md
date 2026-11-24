# AC-EXEC-002

Covers: R-EXEC-002
Kind: generated-test

```gherkin
Given an in-memory DuckDB connection (connectors), the dialect-core BaseDialect, and audit_schema "dmt_meta"
When apply runs an empty plan twice
Then after the first run dmt_meta.dmt_audit and dmt_meta.dmt_deploy_lock exist, and the second run does not try to create them again (no error); the two results have different invocation_ids, dmt_audit has one row for each, and no lock row remains
```
