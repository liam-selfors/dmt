# AC-SNOW-006

Covers: R-SNOW-005
Kind: generated-test

```gherkin
Given dialect()
When introspection_queries(["core", "Sales"], database="DW") is called, and with database None
Then it returns the six query names; key_constraints contains "SHOW PRIMARY KEYS IN DATABASE DW" and "SHOW UNIQUE KEYS IN DATABASE DW" and "->>"; foreign_keys contains "SHOW IMPORTED KEYS IN DATABASE DW"; columns references DW.INFORMATION_SCHEMA.COLUMNS and filters the schema case-insensitively (its text, compared ignoring case, contains the quoted literals 'core' and 'sales' and an UPPER( or LOWER( call); the second call raises ValueError
```
