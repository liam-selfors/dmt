# AC-EXEC-006

Covers: R-EXEC-006
Kind: generated-test

```gherkin
Given two successful applies for project shop target dev with manifests M1 then M2, a failed later apply, and one for target prod
When read_previous(conn, dialect, audit_schema, "shop", "dev") is called, and on a schema without audit tables
Then the first returns M2 and the second None
```
