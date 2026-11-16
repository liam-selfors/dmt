# AC-EXEC-005

Covers: R-EXEC-005
Kind: generated-test

```gherkin
Given a DuckDB connection and a successful plan creating table core.t for manifest M
When apply completes
Then dmt_audit has one row with status success, steps_total equal to the step count, and manifest_json that manifest_from_dict turns back into M; and no lock row remains
```
