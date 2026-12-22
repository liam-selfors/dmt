# AC-SCH-007

Covers: R-SCH-006
Kind: generated-test

```gherkin
Given documents {"version": 1, "api": {"shapes": {"S": {"f": F}}}} with F in turn {"type": "integer", "column": "a.b"}, {"nullable": true}, 5, {"type": 5}, {"type": "integer", "nullable": "yes"} and ["integer"]
When validate is called on each
Then the first two each give one issue at "/api/shapes/S/f" with "exactly one of type or column is required"; the third one at that pointer with "must be a string, a list or a mapping"; the fourth one at "/api/shapes/S/f/type" with "must be a string or a list"; the fifth one at "/api/shapes/S/f/nullable" with "must be a boolean"; and the last none
```
