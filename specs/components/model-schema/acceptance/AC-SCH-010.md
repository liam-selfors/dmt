# AC-SCH-010

Covers: R-SCH-007
Kind: generated-test

```gherkin
Given model files whose single column default is, in turn, "x", 0, 1.5, false, {"sql": "now()"}, null, [1], {"sql": 1}, {} and {"sql": "a", "kind": "b"}
When validate runs on each
Then the first six give no issues; [1] gives exactly one issue "must be a string, a number, a boolean or a mapping" at /entities/0/columns/0/default; {"sql": 1} gives "must be a string" at /entities/0/columns/0/default/sql; {} gives "missing required key sql"; the last gives "unknown key kind"
And json_schema()["$id"] is "https://github.com/liam-selfors/dmt/schemas/model-file/v1.json"
```
