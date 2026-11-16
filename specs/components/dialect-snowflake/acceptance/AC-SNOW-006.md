# AC-SNOW-006

Covers: R-SNOW-005
Kind: generated-test

```gherkin
Given dialect()
When introspection_queries(["core", "Sales"], database="DW") is called, and with database None
Then it returns the six query names; key_constraints contains "SHOW PRIMARY KEYS IN DATABASE DW" and "SHOW UNIQUE KEYS IN DATABASE DW" and "->>"; foreign_keys contains "SHOW IMPORTED KEYS IN DATABASE DW"; columns references DW.INFORMATION_SCHEMA.COLUMNS and "core" and "sales" lower-cased in a case-insensitive filter; the second call raises ValueError
```
