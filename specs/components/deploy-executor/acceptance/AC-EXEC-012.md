# AC-EXEC-012

Covers: R-EXEC-002
Kind: generated-test

```gherkin
Given an in-memory DuckDB connection (connectors) on which "CREATE SCHEMA \"My Audit\"" has run, wrapped so that it records every SQL text passed to execute afterwards, and a BaseDialect subclass whose introspection_queries adds a `schemas` query "SELECT 'main' AS schema_name UNION ALL SELECT 'Audit' AS schema_name UNION ALL SELECT 'My Audit' AS schema_name" and whose fold_identifier returns name.lower()
When apply runs an empty plan with audit_schema "Audit"
Then that dialect's create_schema SQL for "Audit" is among the recorded statements (the unquoted Audit refers to audit, which the query doesn't list), the result has status success, and the table dmt_audit exists in schema audit
When apply runs an empty plan with audit_schema "My Audit"
Then no recorded statement of that run is the create_schema SQL for "My Audit", the result has status success, and the table dmt_audit exists in schema "My Audit"
```
