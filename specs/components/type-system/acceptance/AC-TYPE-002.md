# AC-TYPE-002

Covers: R-TYPE-002
Kind: generated-test

```gherkin
Given the texts "varchar(20)", "NUMBER(12,4)", "int64", "double", "timestamptz", "jsonb", "varbinary(16)" and "nchar(3)"
When parse_type is called on each and the result passed to format_type
Then the outputs are "string(20)", "decimal(12,4)", "bigint", "float64",
  "timestamp_tz", "json", "binary(16)" and "char(3)"
```
