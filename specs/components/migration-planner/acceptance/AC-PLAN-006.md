# AC-PLAN-006

Covers: R-PLAN-006
Kind: generated-test

```gherkin
Given a catalog and previous where core.x must be dropped and core.y gains a column, and select ["entity.shop.y"]
When plan is called
Then the only change is add_column on core.y and warnings contains "drop_table changes are skipped when selecting"
```
