# AC-FEXP-002

Covers: R-FEXP-002
Kind: generated-test

```gherkin
Given that manifest without an api, and with the api and adapter_type "snowflake"
When export is called on each
Then both raise ExportError, with the messages "the project has no api section" and "a FastAPI app can be exported for duckdb and postgres targets, not snowflake"
```
