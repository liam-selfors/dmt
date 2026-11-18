# AC-BQ-006

Covers: R-BQ-005
Kind: generated-test

```gherkin
Given dialect()
When introspection_queries(["core", "sales"], database="my-proj") is called, and with database None
Then every query except checks contains "`my-proj`.core.INFORMATION_SCHEMA" and "`my-proj`.sales.INFORMATION_SCHEMA" joined by UNION ALL, tables reads TABLE_OPTIONS, columns reads COLUMN_FIELD_PATHS, foreign_keys reads CONSTRAINT_COLUMN_USAGE, and checks (BigQuery has no CHECK constraints) is one SELECT that sqlglot parses with read="bigquery" and that ends with "LIMIT 0"; the second call raises ValueError
```
