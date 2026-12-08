# AC-SNOW-014

Covers: R-SNOW-005, R-SNOW-006
Kind: generated-test

```gherkin
Given dialect()
When introspection_queries(["core"], database="DW") is called, and build_catalog is called on rows tables [CORE/T/null], columns [CORE/T/AMOUNT ordinal 1 "NUMBER(38,0)" YES null null NO] and checks [CORE/T/CK_T_AMOUNT "AMOUNT >= 0"]
Then the checks query contains "DW.INFORMATION_SCHEMA.CHECK_CONSTRAINTS", "CHECK_CLAUSE" and "CONSTRAINT_TABLE", and its text, compared ignoring case, contains the quoted literal 'core' and an UPPER( or LOWER( call; the indexes query is unchanged; and node table.core.t has one check named CK_T_AMOUNT with expression "AMOUNT >= 0"
```
