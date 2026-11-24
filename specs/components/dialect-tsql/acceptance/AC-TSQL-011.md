# AC-TSQL-011

Covers: R-TSQL-003
Kind: generated-test

`s` is `dialect("sqlserver")`, `y` is `dialect("synapse")`. Node `o` is `orders` in schema `core` with description `it's`; column `a` is `amount decimal(10,2)` nullable false with description `Total`; `a2` is `amount decimal(12,2)` nullable true. `ARGS(v)` stands for `@name = N'MS_Description', @value = N'<v>', @level0type = N'SCHEMA', @level0name = N'core', @level1type = N'TABLE', @level1name = N'orders'`.

```gherkin
Given s and y
When the renderers below are called
Then s.alter_column_nullable(o, a2) and s.alter_column_type(o, a2, old=a) are each ["ALTER TABLE core.orders ALTER COLUMN amount DECIMAL(12,2) NULL"]
And s.rename_table(o, "orders_v2") is ["EXEC sp_rename 'core.orders', 'orders_v2'"] and y.rename_table(o, "orders_v2") is ["RENAME OBJECT core.orders TO orders_v2"]
And s.rename_column(o, "amount", "total") is ["EXEC sp_rename 'core.orders.amount', 'total', 'COLUMN'"]
And s.comment_table(o) is ["IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID('core.orders') AND minor_id = 0 AND name = N'MS_Description') BEGIN EXEC sp_updateextendedproperty ARGS(it''s) END ELSE BEGIN EXEC sp_addextendedproperty ARGS(it''s) END"]
And s.comment_column(o, a) is ["IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = OBJECT_ID('core.orders') AND minor_id = COLUMNPROPERTY(OBJECT_ID('core.orders'), 'amount', 'ColumnId') AND name = N'MS_Description') BEGIN EXEC sp_updateextendedproperty ARGS(Total), @level2type = N'COLUMN', @level2name = N'amount' END ELSE BEGIN EXEC sp_addextendedproperty ARGS(Total), @level2type = N'COLUMN', @level2name = N'amount' END"]
And s.limit_query("SELECT 1", 5) is "SELECT TOP 5 * FROM (SELECT 1) dmt_s"
And s.grant(o, {"privilege": "all", "to": ["a]b"]}) is ["GRANT SELECT, INSERT, UPDATE, DELETE ON core.orders TO [a]]b]"] and s.grant(o, {"privilege": "select", "to": ["bi"]}) is ["GRANT SELECT ON core.orders TO [bi]"]
And every statement above parses with sqlglot read="tsql"
```
