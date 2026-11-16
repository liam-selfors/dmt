# AC-INTRO-002

Covers: R-INTRO-002
Kind: generated-test

```gherkin
Given a fake connection whose query returns canned rows per SQL text and records calls, and a fake dialect whose introspection_queries returns {"tables": "Q1", "columns": "Q2"} and whose build_catalog returns a Manifest built from its argument
When introspect(conn, dialect, ["core"], database="dw") is called
Then the dialect received (["core"], "dw"), the connection ran Q1 and Q2, build_catalog received {"tables": rows1, "columns": rows2}, and the result metadata has dmt_schema_version 1
```
