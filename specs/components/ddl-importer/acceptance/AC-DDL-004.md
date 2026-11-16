# AC-DDL-004

Covers: R-DDL-004
Kind: generated-test

```gherkin
Given text "CREATE VIEW v AS SELECT 1; THIS IS NOT SQL; CREATE TABLE a (x INT);"
When import_ddl(text, "duckdb") is called
Then the catalog has table.public.a and warnings name statement 1 (create view) and statement 2 (unparsable)
```
