# AC-DBX-004

Covers: R-DBX-003
Kind: generated-test

```gherkin
Given dialect() and node main.core.orders with column note string described "n" and grants [select to ["analysts"], update to ["etl"]]
When comment_column, grant and alter_column_type are called
Then comment_column is ["ALTER TABLE main.core.orders ALTER COLUMN note COMMENT 'n'"], grant returns "GRANT SELECT ON TABLE main.core.orders TO `analysts`" and "GRANT MODIFY ON TABLE main.core.orders TO `etl`", and alter_column_type raises UnsupportedOperation
```
