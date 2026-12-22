# AC-DIFF-027

Covers: R-DIFF-003
Kind: generated-test

```gherkin
Given a catalog table core.a with column id, and desired columns id, note (nullable, description "A note") and plain (nullable, no description)
When diff is called with a dialect whose capabilities have comments true
Then the changes are add_column note, add_column plain and one alter_column_comment, for note, classified safe with detail {"from": "", "to": "A note"}
And with comments false the changes are the two add_column only
```
