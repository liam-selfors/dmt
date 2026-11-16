# AC-TSQL-004

Covers: R-TSQL-003
Kind: generated-test

```gherkin
Given dialect() and node core.orders with column note string(20) (old default "'a'", new default "'b'") and description "Orders"
When add_column, alter_column_default (old=the column with default 'a'), rename_column(note, memo), drop_index(ix_x), comment_table and create_schema("core") are called
Then they return ["ALTER TABLE core.orders ADD note NVARCHAR(20) CONSTRAINT df_orders_note DEFAULT 'b' NULL"], the DROP CONSTRAINT df_orders_note then ADD CONSTRAINT df_orders_note DEFAULT 'b' FOR note pair, ["EXEC sp_rename 'core.orders.note', 'memo', 'COLUMN'"], ["DROP INDEX ix_x ON core.orders"], one statement containing sp_updateextendedproperty, sp_addextendedproperty and N'MS_Description', and ["IF SCHEMA_ID('core') IS NULL EXEC('CREATE SCHEMA core')"]
```
