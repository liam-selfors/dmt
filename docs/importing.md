# Importing an existing database

`dmt import warehouse --schema <schema> --out models` reads the tables of
a schema and writes one model file for each. The files always compile, and
`dmt plan` right after the import has no changes. Name every schema whose
tables reference each other in one command, with `--schema` repeated.

## What the files say

| In the database | In the model |
| --- | --- |
| `serial`, or a default that is `nextval` of the column's own sequence | `identity: true` |
| A literal, `now()` or `current_date` as a default | the same default, such as `default: "'new'"` |
| Any other default, such as `gen_random_uuid()` | raw SQL: `default: {sql: "gen_random_uuid()"}` |
| An enum type | `type: string` and `accepted_values` with the enum's labels |
| A check that dmt made from `accepted_values` | `accepted_values` |
| Any other check | a check, with the expression as the database prints it |

A default with a quote in it is written in double quotes, so it reads as
the SQL it is: `default: "'it''s'"`.

The column of an enum type keeps that type. The plan leaves it alone for
as long as the model's `accepted_values` are the enum's labels, in any
order. When they differ, the plan changes the column to text with a check,
which is a destructive change and needs `--allow-destructive`. To keep the
enum, change its labels in the database (`ALTER TYPE ... ADD VALUE`) and
the list in the model together.

## What is left out

A model can't say everything a database holds. The import prints one line
on standard error for each thing it leaves out:

```
warning: skipped column price_with_tax on shop.product: a generated column can't be modelled yet
warning: skipped column seen_from on shop.customer: type inet can't be modelled yet
warning: skipped index ux_orders_note on shop.orders: an expression or partial index can't be modelled yet
warning: skipped view shop.open_orders: dmt doesn't model views
```

The same goes for a name that model files don't allow, such as one with a
space, for a key, check or index that uses a column that was left out,
and for a foreign key to a table outside the imported schemas. A schema
whose name needs quotes, such as `My Sales`, can't be written in a model
file yet, so its tables are skipped, each with a line
(liam-selfors/dmt#98).

A plan leaves these things alone: it never drops or changes a column,
constraint or index that a model can't describe, unless dmt deployed it
itself. It lists them under `unmanaged` in `target/plan.json`. To get rid
of one, drop it by hand. Rebuilding a table does lose them; the plan then
says which, and counts the rebuild as destructive.

dmt doesn't read triggers, functions, sequences or policies, so it doesn't
list them either. An index's sort order, collation and `INCLUDE` columns
are not compared, and `numeric` without a precision is read as
`decimal(38,0)`: give such a column the precision you want before you
create a new database from the model.
