# AC-TYPE-004

Covers: R-TYPE-004
Kind: generated-test

```gherkin
Given the texts " ARRAY< Struct<a : Int , b: VARCHAR(5)> > ", "decimal(9)" and "Timestamp_NTZ"
When format_type(parse_type(text)) is called on each
Then the results are "array<struct<a:integer,b:string(5)>>", "decimal(9,0)"
  and "timestamp", and formatting the parse of each result returns it unchanged
```
