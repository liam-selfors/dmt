# AC-TSQL-014

Covers: R-TSQL-003
Kind: generated-test

`s` is `dialect("sqlserver")`; node `o` is `orders` in schema `core`. Column `st` is `status string(10)` with default `"'new'"`; `st0` is the same column with no default; `st2` has default `"'old'"`.

```gherkin
Given s
When alter_column_default is called as (o, st0, old=st), (o, st, old=st0) and (o, st, old=st2)
Then the first is ["ALTER TABLE core.orders DROP CONSTRAINT df_orders_status"]
And the second is ["ALTER TABLE core.orders ADD CONSTRAINT df_orders_status DEFAULT 'new' FOR status"]
And the third is ["ALTER TABLE core.orders DROP CONSTRAINT df_orders_status", "ALTER TABLE core.orders ADD CONSTRAINT df_orders_status DEFAULT 'new' FOR status"]
```
