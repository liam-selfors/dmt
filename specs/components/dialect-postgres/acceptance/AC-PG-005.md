# AC-PG-005

Covers: R-PG-005
Kind: generated-test

```gherkin
Given node core.t with column amount decimal(12,2)
When alter_column_type is called
Then it returns ["ALTER TABLE core.t ALTER COLUMN amount TYPE DECIMAL(12,2) USING amount::DECIMAL(12,2)"]
```
