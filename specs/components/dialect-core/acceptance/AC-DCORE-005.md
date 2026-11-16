# AC-DCORE-005

Covers: R-DCORE-005
Kind: generated-test

```gherkin
Given BaseDialect(quoting=False) and BaseDialect(quoting=True)
When quote_identifier is called with "customer", "order", "my col" and "a\"b", and render_type with "string(20)", "decimal(10,2)", "timestamp_tz", "float64", "geography"
Then without quoting the results are customer, "order", "my col" and "a""b"; with quoting "customer" is quoted too;
  the types are VARCHAR(20), DECIMAL(10,2), TIMESTAMP WITH TIME ZONE, DOUBLE PRECISION, and geography raises UnsupportedOperation
```
