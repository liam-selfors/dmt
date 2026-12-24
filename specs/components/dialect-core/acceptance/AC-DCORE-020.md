# AC-DCORE-020

Covers: R-DCORE-012
Kind: generated-test

```gherkin
Given table core.t with column a (boolean, default "true", default_sql true), column b (timestamp_tz, default "current_timestamp", default_sql true) and column c (boolean, default "true", default_sql false)
When BaseDialect() renders create_table(t, {}), add_column for a and alter_column_default for b
Then the CREATE TABLE contains "a BOOLEAN DEFAULT true", "b " followed by its type and " DEFAULT current_timestamp", and "c BOOLEAN DEFAULT TRUE"; add_column contains "DEFAULT true"; and alter_column_default contains "SET DEFAULT current_timestamp" (each case-sensitive)
```
