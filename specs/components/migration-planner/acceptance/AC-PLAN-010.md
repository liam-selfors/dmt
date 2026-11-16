# AC-PLAN-010

Covers: R-PLAN-002
Kind: generated-test

```gherkin
Given the dialect-core BaseDialect and a catalog where column core.t.note is string(20) but the manifest has string(40)
When plan is called
Then there is exactly one step of kind alter_column_type, classification safe, whose sql is the dialect alter_column_type statement
```
