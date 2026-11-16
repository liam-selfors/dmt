# AC-PLAN-007

Covers: R-PLAN-007
Kind: generated-test

```gherkin
Given a plan creating one table on duckdb
When plan_to_dict is called
Then it has keys metadata, project_name, target_name, adapter_type, steps, summary, has_destructive, enforcement, warnings, unmanaged; enforcement holds that entity's modes; steps[0].index is 1
```
