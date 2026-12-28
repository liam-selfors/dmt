# AC-DIFF-041

Covers: R-DIFF-001
Kind: generated-test

```gherkin
Given BaseDialect, previous None, and catalog tables core.a and core.b, each with the column id integer
When diff is called with a manifest whose only entity is core.b (id integer) with renamed_from "a"
Then there is no rename_table and no change for core.b, and unmanaged is ["core.a"]
```
