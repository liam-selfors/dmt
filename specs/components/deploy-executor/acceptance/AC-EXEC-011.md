# AC-EXEC-011

Covers: R-EXEC-002
Kind: generated-test

```gherkin
Given an in-memory DuckDB connection (connectors) on which "CREATE SCHEMA dmt_meta" has run, wrapped so that it records every SQL text passed to execute afterwards, and a BaseDialect subclass whose introspection_queries adds a `schemas` query "SELECT 'main' AS schema_name UNION ALL SELECT 'dmt_meta' AS schema_name" and whose fold_identifier returns name.lower()
When apply runs an empty plan with audit_schema "dmt_meta", then again with audit_schema "DMT_META"
Then no recorded statement is that dialect's create_schema SQL for "dmt_meta" or for "DMT_META", both results have status success, and dmt_meta.dmt_audit exists
And with the plain BaseDialect and audit_schema "dmt_meta2", the create_schema SQL for "dmt_meta2" is among the recorded statements and dmt_meta2.dmt_audit exists afterwards
```
