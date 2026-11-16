# AC-DTASK-010

Covers: R-DTASK-008
Kind: generated-test

```gherkin
Given nothing
When run_results("apply", "success", [{"index": 1}], 1.5) is called
Then it returns a dict with metadata.dmt_schema_version 1, command "apply", status "success", elapsed_seconds 1.5 and the results
```
