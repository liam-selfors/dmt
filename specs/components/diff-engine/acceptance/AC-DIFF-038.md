# AC-DIFF-038

Covers: R-DIFF-005
Kind: generated-test

```gherkin
Given Cm, a BaseDialect subclass whose capabilities equal the base's except comments true, previous None, and catalog table core.t with description "" and the columns a (integer, description None) and b (integer, description "old")
When diff is called with a desired core.t whose description is "T", whose a has the description "A" and whose b has none
Then the changes are exactly alter_table_comment with detail {"from": "", "to": "T"}, alter_column_comment for a with detail {"from": "", "to": "A"} and alter_column_comment for b with detail {"from": "old", "to": ""}
When the desired core.t has no description, a has none and b has "old"
Then there are no changes
```
