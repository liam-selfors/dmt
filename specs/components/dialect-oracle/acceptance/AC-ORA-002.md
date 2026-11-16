# AC-ORA-002

Covers: R-ORA-002
Kind: generated-test

```gherkin
Given dialect()
When render_type is called on string, string(20), string(5000), bigint, boolean, binary(16), uuid, time, and logical_type on "NUMBER(19)", "NUMBER(8)", "VARCHAR2(20 CHAR)", "BINARY_DOUBLE", "NUMBER"
Then the results are CLOB, VARCHAR2(20 CHAR), CLOB, NUMBER(19), NUMBER(1), RAW(16), CHAR(36 CHAR), UnsupportedOperation; bigint, decimal(8,0), string(20), float64, decimal(38,10)
```
