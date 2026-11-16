# AC-CTASK-002

Covers: R-CTASK-002
Kind: generated-test

```gherkin
Given a minimal project "shop" without any profiles.yml anywhere (HOME pointed at an empty temp dir), and the same project with a duckdb profile whose target schema is "main"
When main(["compile", "--project-dir", dir]) runs, and build_context is called for the second
Then the first returns 3 and stderr mentions profiles; the second context has project.defaults schema "main" and audit_schema "main" and a dialect named duckdb
```
