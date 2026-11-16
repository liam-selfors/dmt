# AC-TYPE-001

Covers: R-TYPE-001
Kind: generated-test

```gherkin
Given the texts "STRING ( 20 )", "decimal(18,2)", "decimal(10)", "decimal", "char", "array<integer>" and "struct<Id: bigint, tags: array<string>>"
When parse_type is called on each
Then the results have name/length/precision/scale string/20/None/None,
  decimal/None/18/2, decimal/None/10/0, decimal/None/38/0, char/1/None/None,
  an array whose element is integer, and a struct whose fields are
  ("Id", bigint) then ("tags", array of string)
```
