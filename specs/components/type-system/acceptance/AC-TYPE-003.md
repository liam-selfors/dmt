# AC-TYPE-003

Covers: R-TYPE-003
Kind: generated-test

```gherkin
Given the texts "integer(4)", "decimal(39,2)", "decimal(5,6)", "string(0)", "array<integer", "struct<a: int, A: int>", "struct<>", "foo" and "integer extra"
When parse_type is called on each
Then each call raises TypeParseError (a ValueError) whose message contains
  the given text
```
