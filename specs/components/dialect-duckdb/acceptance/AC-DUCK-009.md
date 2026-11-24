# AC-DUCK-009

Covers: R-DUCK-004
Kind: generated-test

```gherkin
Given dialect()
When logical_type is called with "VARCHAR", "BLOB", "DOUBLE", "FLOAT", "TIMESTAMP WITH TIME ZONE", "INTEGER[]", "STRUCT(a INTEGER, \"Order\" VARCHAR)", "STRUCT(\"a\"\"b\" INTEGER)", "HUGEINT", "UBIGINT", "UINTEGER", "TINYINT", "DECIMAL(10,2)"
Then the results are string, binary, float64, float32, timestamp_tz, array<integer>, struct<a:integer,Order:string>, struct<a"b:integer>, decimal(38,0), decimal(20,0), bigint, smallint, decimal(10,2)
```
