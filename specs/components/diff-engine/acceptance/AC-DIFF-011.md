# AC-DIFF-011

Covers: R-DIFF-011
Kind: generated-test

```gherkin
Given a snowflake-named fake dialect, previous entity core.t with physical {"snowflake": {"cluster_by": ["a"]}} and desired physical {"snowflake": {"cluster_by": ["b"]}, "bigquery": {"x": 1}}, plus a changed column type
When diff is called
Then the only change for core.t is rebuild_table (destructive) with reason "physical options changed"
```
