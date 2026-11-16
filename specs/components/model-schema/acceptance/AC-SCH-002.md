# AC-SCH-002

Covers: R-SCH-002
Kind: generated-test

```gherkin
Given a document {"version": 1, "entities": [{"name": "c", "columns": [{"name": "id", "type": "bigint", "nullable": "yes"}], "colour": 1}]} and None
When validate is called on each
Then the first returns exactly two issues, at "/entities/0/colour" with "unknown key colour" and at "/entities/0/columns/0/nullable" with "must be a boolean";
  the second returns one issue at "" with "file is empty"
```
