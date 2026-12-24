# AC-DIFF-029

Covers: R-DIFF-005
Kind: generated-test

```gherkin
Given a BaseDialect and catalog table core.t whose columns have the (normalized) defaults "0", "'-3'", "1.50", "0.0000001", "'1000'", "12345678901234567890123456789012345678", "0.3" and "'10'"
And desired columns with the defaults "0", "-3", "1.5", "1e-7", "1E+3", "12345678901234567890123456789012345678", "0.30000000000000004" and "'10'", each with default_sql false
When diff is called
Then there is exactly one alter_column_default, for the seventh column (0.3 and 0.30000000000000004 differ as decimals)
```
